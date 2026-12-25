"""pitcher-report: 全試合を SQLite にまとめ、投手1人につき1ページを作る。

    pitcher-report                # analysis-workspace/cap.sqlite と analysis-workspace/pitchers/*.html

ページの映像は form-view が作った画像を使う。無ければ映像の欄だけを省く。
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sqlite3
import sys
from itertools import combinations
from pathlib import Path

import numpy as np

from .clips import clip_path
from .config import ConfigError
from .console import tolerate_unprintable
from .evaluate import TruthError
from .labels import OUTCOME_LABELS
from .form_view import ABOVE, BEFORE, COLUMNS, SPAN, TILE
from .insights import MIN_FOR_TREND, MIN_PER_TYPE, LEVEL, divergence, outliers, spread, trends
from .series import SERIES, STEP_HZ, STEPS
from .store import build_database

SCALARS = (
    ("wrist_height", "投げる手の高さ（リリース時）"),
    ("glove_peak", "投げない手の最高の高さ"),
    ("lean_release", "体の傾き（リリース時）"),
    ("hip_drop", "腰の沈み"),
)


PRACTICE = OUTCOME_LABELS["no_batter"]
SERIES_LABELS = {key: label for key, label, _ in SERIES}
SCALAR_LABELS = dict(SCALARS)


def _load(db: sqlite3.Connection, pitcher: str) -> list[dict]:
    """投球練習を除いた球を、試合と投げた順に並べて返す。"""
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(
        "SELECT p.* FROM pitches p JOIN games g USING (game_id) WHERE pitcher_id = ? AND ifnull(outcome, '') <> ? "
        "ORDER BY ifnull(g.played_on, ''), g.match_name, g.video_number, seq", (pitcher, PRACTICE))]
    for row in rows:
        row["scalar"], row["error"] = {}, {}
        row["series"] = {key: np.full(len(STEPS), np.nan) for key, _, _ in SERIES}
        for m in db.execute("SELECT metric, at_sec, value, release_error FROM metrics WHERE pitch_key = ?", (row["pitch_key"],)):
            if m["at_sec"] is None:
                row["scalar"][m["metric"]], row["error"][m["metric"]] = m["value"], m["release_error"]
            elif m["metric"] in row["series"]:
                row["series"][m["metric"]][round(m["at_sec"] * STEP_HZ) - STEPS[0]] = m["value"]
    return rows


def _seconds(step: int | None) -> float | None:
    return None if step is None else round(-STEPS[step] / STEP_HZ, 2)


def _column(rows: list[dict], key: str, part: str = "scalar") -> np.ndarray:
    return np.array([np.nan if r[part].get(key) is None else r[part][key] for r in rows], dtype=float)


def _typical(rows: list[dict]) -> dict:
    """系列の全部の時刻を通して、組の中央値にいちばん近い球。"""
    x = np.array([np.concatenate([r["series"][key] for key, _, _ in SERIES]) for r in rows])
    seen = ~np.isnan(x).all(axis=0)
    away = np.abs(x[:, seen] - np.nanmedian(x[:, seen], axis=0))
    usable = (~np.isnan(away)).mean(axis=1) >= 0.8 if seen.any() else np.zeros(len(rows), bool)
    if not usable.any():
        return rows[0]
    return rows[min(np.flatnonzero(usable), key=lambda i: float(np.nanmean(away[i])))]


def _first_question(rows: list[dict], types: list[str]) -> dict:
    answers, pairs = [], []
    for a, b in combinations(types, 2):
        own = [r for r in rows if r["pitch_type"] in (a, b)]
        d = divergence({key: np.array([r["series"][key] for r in own]) for key, _, _ in SERIES},
                       np.array([r["pitch_type"] == b for r in own]), np.array([r["game_id"] for r in own]))
        if d is None:
            continue
        found = {k: v for k, v in d.start.items() if v is not None}
        if found:
            step = min(found.values())
            parts = "」「".join(SERIES_LABELS[k] for k, v in found.items() if v == step)
            when = f"{_seconds(0):.0f}秒以上前から" if step == 0 else f"約{_seconds(step):.1f}秒前から"
            answers.append(f"{a}と{b}は、リリースの{when}「{parts}」に差が出ています。")
            full = {k: v for k, v in d.apart.items() if v is not None}
            if full:
                key = min(full, key=full.get)
                answers.append(f"約{_seconds(full[key]):.1f}秒前には、「{SERIES_LABELS[key]}」の範囲が重ならなくなります。")
        else:
            step = None
            answers.append(f"{a}と{b}は、球数が少なく、差があるかを言えません。" if d.level > 0.499
                           else f"{a}と{b}の間に、はっきりした差は見つかりませんでした。")
        pairs.append({"types": [a, b], "step": step, "example": [
            _typical([r for r in own if r["pitch_type"] == t])["pitch_key"] for t in (a, b)],
            "series": [{"label": SERIES_LABELS[k], "start": _seconds(d.start[k]), "apart": _seconds(d.apart[k])} for k in d.start]})
    if not answers:
        answers = [f"{MIN_PER_TYPE}球以上ある球種が2つ揃うと、答えを出せます。"]
    return {"answer": answers, "pairs": pairs}


def _second_question(rows: list[dict], types: list[str]) -> dict:
    table, odd = [], {}
    for t in types:
        own = [r for r in rows if r["pitch_type"] == t]
        games = np.array([r["game_id"] for r in own])
        for key, label in SCALARS:
            values, errors = _column(own, key), _column(own, key, "error")
            size = spread(values, games)
            if size is None:
                continue
            error = None if np.isnan(errors).all() else float(np.nanmedian(errors))
            table.append({"type": t, "label": label, "count": int((~np.isnan(values)).sum()), "median": float(np.nanmedian(values)),
                          "spread": size, "error": error})
            for i in outliers(values, games):
                odd.setdefault(own[i]["pitch_key"], []).append(label)
    if not table:
        return {"answer": [f"{MIN_PER_TYPE}球以上ある球種があると、答えを出せます。"], "table": [], "odd": {}}
    answer = ([f"同じ球種の中で、いつもの形から大きく外れた球が{len(odd)}球あります。"] if odd
              else ["同じ球種の中で、いつもの形から大きく外れた球は見つかりませんでした。"])
    for t in types:
        own = [r for r in table if r["type"] == t and (r["error"] is None or r["spread"] > r["error"])]
        if own:
            top = max(own, key=lambda r: r["spread"])
            answer.append(f"{t}でいちばんばらつくのは「{top['label']}」です（標準偏差 {top['spread']:.2f}）。")
    unclear = [label for _, label in SCALARS if (same := [r for r in table if r["label"] == label])
               and all(r["error"] is not None and r["spread"] <= r["error"] for r in same)]
    if unclear:
        answer.append(f"「{'」「'.join(unclear)}」のばらつきは小さく、測り方の誤差と区別できません。")
    return {"answer": answer, "table": table, "odd": odd}


def _third_question(rows: list[dict], types: list[str]) -> dict:
    own = [r for r in rows if r["pitch_type"] in types]
    result = trends({key: _column(own, key) for key, _ in SCALARS}, np.array([r["seq"] for r in own]),
                    np.unique([f"{r['game_id']}/{r['pitch_type']}" for r in own], return_inverse=True)[1]) if own else None
    if result is None:
        return {"answer": [f"球種を入力した球が{MIN_FOR_TREND}球以上あると、答えを出せます。"], "table": []}
    table = [{"label": SCALAR_LABELS[t.metric], "change": t.change, "p": t.p} for t in result]
    moved = [t for t in result if t.p < LEVEL]
    answer = [f"後半は「{SCALAR_LABELS[t.metric]}」が{'大きく' if t.change > 0 else '小さく'}なっています（差 {t.change:+.2f}）。" for t in moved]
    return {"answer": answer or [f"{len(own)}球の中では、はっきりした変化は見つかりませんでした。"], "table": table}


def analyze(rows: list[dict], root: Path) -> dict:
    """root は作業フォルダの親（analysis-workspace/games）。"""
    count: dict[str, int] = {}
    for r in rows:
        if r["pitch_type"]:
            count[r["pitch_type"]] = count.get(r["pitch_type"], 0) + 1
    order = sorted(count, key=lambda t: (-count[t], t))
    types = [t for t in order if count[t] >= MIN_PER_TYPE]
    pitches = []
    for r in rows:
        sheet = root / r["game_id"] / "reports" / "form-view" / f"{r['pitch_id']}.jpg"
        pitches.append({
            "key": r["pitch_key"], "game": r["game_id"], "id": r["pitch_id"], "clip": clip_path(root / r["game_id"] / "pitches" / r["pitch_id"]).name,
            "seq": r["seq"], "type": r["pitch_type"] or "",
            "outcome": r["outcome"] or "", "scalar": {k: r["scalar"].get(k) for k, _ in SCALARS}, "sheet": sheet.is_file(),
            "series": {k: [None if np.isnan(v) else round(float(v), 3) for v in r["series"][k]] for k, _, _ in SERIES}})
    return {"types": order, "counts": count, "untyped": sum(not r["pitch_type"] for r in rows), "pitches": pitches,
            "q1": _first_question(rows, types), "q2": _second_question(rows, types), "q3": _third_question(rows, types)}


def write_pages(database: Path, games: Path, out: Path) -> tuple[list[Path], list[str]]:
    """作ったページと、投球練習しか無くて省いた投手を返す。"""
    template = Path(__file__).with_name("pitcher_report.html").read_text(encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    written, skipped = [], []
    db = sqlite3.connect(database)
    try:
        for pitcher, name in db.execute("SELECT pitcher_id, name FROM pitchers ORDER BY pitcher_id").fetchall():
            rows = _load(db, pitcher)
            if not rows:
                skipped.append(name)
                continue
            data = {**analyze(rows, games), "scalars": SCALARS, "seriesInfo": SERIES, "hz": STEP_HZ, "last": len(STEPS) - 1,
                    "tile": TILE, "columns": COLUMNS, "before": BEFORE, "span": SPAN, "above": ABOVE}
            text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
            path = out / (re.sub(r'[\\/:*?"<>|\s]+', "_", pitcher) + ".html")
            path.write_text(template.replace("__TITLE__", html.escape(name)).replace("__DATA__", text), encoding="utf-8")
            written.append(path)
    finally:
        db.close()
    return written, skipped


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="pitcher-report", description="全試合を SQLite にまとめ、投手ごとのページを作る")
    p.add_argument("--workspace", type=Path, default=Path("analysis-workspace"), help="games フォルダがある場所")
    root = p.parse_args(argv).workspace
    try:
        database = root / "cap.sqlite"
        names, without = build_database(root / "games", database)
        print(f"{database}（{len(names)}試合: {', '.join(names)}）")
        if without:
            print(f"config.json に pitchers が無いので入れなかった試合: {', '.join(without)}")
        written, skipped = write_pages(database, root / "games", root / "pitchers")
    except (TruthError, ConfigError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    if skipped:
        print(f"投球練習だけなのでページを作らなかった投手: {', '.join(skipped)}")
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
