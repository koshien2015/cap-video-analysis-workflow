"""dashboard: 全試合の投球を、絞り込みのできる1つのページにまとめる。

    dashboard                # analysis-workspace/dashboard/index.html と dashboard.json を作る

ページは dashboard.json の中身だけで動く。ファイル1つを渡せば、映像以外は別の PC でも見られる。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

import numpy as np

from .config import ConfigError
from .console import tolerate_unprintable
from .course import AUTO_POINTS, METRICS
from .course_rows import PRACTICE
from .evaluate import TruthError
from .inputs import FILE, load_inputs
from .labels import OUTCOMES
from .pitches import game_config, iter_pitches
from .insights import MIN_PER_TYPE
from .relations import relate_ball, spread
from .store import build_database
from .trajectory import Spot, fit
from .workspace import Workspace, read_json, write_json

VERSION = "dashboard/0.4"
"""形を変えたら上げ、app/shared/analysis.ts と app/shared/samples/dashboard.json も合わせて直す"""
BEFORE_SEC, AFTER_SEC, SKELETON_HZ = 1.0, 0.6, 30
MIN_SCORE = 0.3
SWUNG = {label: swung for _, label, swung in OUTCOMES}
LABELS = {key: label for key, label, _ in OUTCOMES}
BALLS = (LABELS["ball"], LABELS["hit_by_pitch"])
IN_PLAY = (LABELS["in_play_out"], LABELS["in_play_hit"])


def _skeleton(pitch, spots: list[Spot]) -> dict:
    """リリースからの秒でそろえた、17点の画面上の位置。見えない点は null。"""
    step, release = max(1, round(pitch.fps / SKELETON_HZ)), pitch.release.frame
    frames = []
    for s in pitch.track.samples:
        at = (s.frame_index - release) / pitch.fps
        if (s.frame_index - release) % step or not -BEFORE_SEC <= at <= AFTER_SEC:
            continue
        joints = [None] * 17 if s.person is None else [
            None if score < MIN_SCORE or np.isnan(p).any() else [round(float(p[0])), round(float(p[1]))]
            for p, score in zip(s.person.keypoints, s.person.scores)]
        frames.append([round(at, 3), joints])
    return {"frames": frames, "cap": [[s.at_sec, round(s.px), round(s.py)] for s in spots],
            "clipSec": round((release - pitch.start_frame) / pitch.fps, 3)}


def _typical_poses(pitches: list[dict], skeletons: dict[str, dict]) -> list[dict]:
    """試合、投手、球種ごとの、骨格の中央値。カメラの位置が変わるので、試合をまたいでは重ねない。"""
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for p in pitches:
        if (own := skeletons.get(p["key"])) and own["frames"]:
            groups.setdefault((p["game"], p["pitcher"], p["type"]), []).append(own)
    result = []
    for (game, pitcher, kind), members in groups.items():
        at: dict[float, list[list]] = {}
        for own in members:
            for sec, joints in own["frames"]:
                at.setdefault(sec, []).append(joints)
        frames = []
        for sec, seen in sorted(at.items()):
            if len(seen) * 2 < len(members):
                continue  # 端の時刻は写っている球が入れ替わり、骨格が跳ねる
            joints = []
            for points in zip(*seen):
                found = [q for q in points if q is not None]
                joints.append([round(float(v)) for v in np.median(found, axis=0)] if len(found) * 2 >= len(members) else None)
            frames.append([sec, joints])
        result.append({"game": game, "pitcher": pitcher, "type": kind, "count": len(members), "frames": frames})
    return result


def _pitch(row: sqlite3.Row, form: dict[str, float], spots: list[Spot]) -> dict:
    outcome, known = row["outcome"] or "", SWUNG.get(row["outcome"] or "") is not None
    return {
        "key": row["pitch_key"], "game": row["game_id"], "id": row["pitch_id"], "seq": row["seq"], "pitcher": row["pitcher_id"],
        "type": row["pitch_type"] or "", "outcome": outcome, "group": row["outcome_group"],
        "swung": SWUNG.get(outcome), "whiff": outcome == LABELS["swinging_strike"],
        "ball": outcome in BALLS if known else None, "inPlay": outcome in IN_PLAY, "hit": outcome == LABELS["in_play_hit"],
        "side": row["batter_side"] or "", "course": None if row["x"] is None else [row["x"], row["z"]],
        "bounced": bool(row["bounced"]), "extended": bool(row["extended"]),
        "zone": None if row["zone_top"] is None else [round(row["zone_bottom"], 3), round(row["zone_top"], 3)],
        "inZone": None if row["in_zone"] is None else bool(row["in_zone"]),
        "form": {key: form.get(key) for key, _, _ in METRICS}, "curve": fit(spots),
        "atBat": row["at_bat_key"], "atBatPitch": row["at_bat_pitch"], "count": None if row["balls"] is None else [row["balls"], row["strikes"]],
        "speed": row["speed_kmh"],
    }


def _pitcher(row: sqlite3.Row, pitches: list[dict], errors: dict[str, dict[str, float | None]]) -> dict:
    kinds, games = (np.array([p[k] for p in pitches]) for k in ("type", "game"))
    strata = np.array([f"{p['game']}/{p['type']}" for p in pitches])
    metrics = {key: np.array([np.nan if p["form"][key] is None else p["form"][key] for p in pitches], dtype=float) for key, _, _ in METRICS}
    ball = np.array([np.nan if p["ball"] is None else float(p["ball"]) for p in pitches])
    judged = [p for p in pitches if p["ball"] is not None]
    moved = {key: [e for p in judged if (e := errors.get(p["key"], {}).get(key)) is not None] for key in metrics}
    typical = {key: float(np.median(v)) if v else None for key, v in moved.items()}
    # 結果が未入力の球には、投球練習が残っているかもしれないので使わない
    known = ~np.isnan(ball)
    own = {kind: known & (kinds == kind) for kind in sorted(set(kinds.tolist()))}
    steadiness = [{"type": kind, "count": int(at.sum()), "spread": {key: spread(v[at], games[at]) for key, v in metrics.items()}}
                  for kind, at in sorted(own.items(), key=lambda item: -item[1].sum()) if at.sum() >= MIN_PER_TYPE]
    return {"id": row["pitcher_id"], "name": row["name"], "team": row["team"],
            "relations": relate_ball(metrics, ball, strata, games, typical), "steadiness": steadiness}


def build_data(database: Path, games: Path) -> dict:
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    try:
        form: dict[str, dict[str, float]] = {}
        errors: dict[str, dict[str, float | None]] = {}
        for m in db.execute("SELECT * FROM metrics WHERE metric LIKE 'delivery\\_%' ESCAPE '\\'"):
            name = m["metric"].removeprefix("delivery_")
            form.setdefault(m["pitch_key"], {})[name] = round(m["value"], 4)
            errors.setdefault(m["pitch_key"], {})[name] = m["release_error"]
        spots: dict[str, list[Spot]] = {}
        for t in db.execute("SELECT * FROM trajectory ORDER BY pitch_key, at_sec"):
            spots.setdefault(t["pitch_key"], []).append(Spot(t["at_sec"], t["px"], t["py"], t["x"], t["z"], bool(t["bounced"])))
        rows = db.execute(
            "SELECT p.*, c.x, c.z, c.extended, c.bounced, c.zone_bottom, c.zone_top, c.in_zone, c.batter_side FROM pitches p "
            "JOIN games g USING (game_id) LEFT JOIN courses c USING (pitch_key) WHERE ifnull(p.outcome, '') <> ? "
            "ORDER BY ifnull(g.played_on, ''), g.match_name, g.video_number, p.pitch_id", (PRACTICE,)).fetchall()
        pitches = [_pitch(r, form.get(r["pitch_key"], {}), spots.get(r["pitch_key"], [])) for r in rows]
        found = db.execute("SELECT * FROM games ORDER BY ifnull(played_on, ''), match_name, video_number").fetchall()
        at_bats = db.execute("SELECT * FROM at_bats ORDER BY game_id, seq").fetchall()
        people = db.execute("SELECT * FROM pitchers ORDER BY team = 'opponent', name").fetchall()
    finally:
        db.close()
    played, skeletons = [], {}
    shown = {p["key"] for p in pitches}
    for g in found:
        ws, own = Workspace(games / g["game_id"]), [p for p in pitches if p["game"] == g["game_id"]]
        releases = 0
        for pitch in iter_pitches(ws):
            key = f"{g['game_id']}/{pitch.pitch_id}"
            if key in shown and pitch.release.frame is not None:
                releases += 1
                skeletons[key] = _skeleton(pitch, spots.get(key, []))
        played.append({"id": g["game_id"], "match": g["match_name"], "number": g["video_number"], "playedOn": g["played_on"] or "", "venue": g["venue"] or "", "status": {
            "pitches": len(own), "confirmed": load_inputs(ws).truth is not None, "marks": game_config(ws).marks is not None,
            "released": releases, "results": sum(bool(p["outcome"]) for p in own), "typed": sum(bool(p["type"]) for p in own),
            "course": sum(p["course"] is not None or p["bounced"] for p in own)}})
    return {"version": VERSION, "games": played, "metrics": [{"key": k, "label": label, "help": text} for k, label, text in METRICS],
            "pitchers": [_pitcher(r, own, errors) for r in people if (own := [p for p in pitches if p["pitcher"] == r["pitcher_id"]])],
            "atBats": [{"key": a["at_bat_key"], "game": a["game_id"], "seq": a["seq"], "inning": a["inning"], "half": a["half"],
                        "batter": a["batter"], "side": a["batter_side"] or "", "result": a["result"], "status": a["status"], "note": a["note"]}
                       for a in at_bats],
            "pitches": pitches, "skeletons": skeletons, "poses": _typical_poses(pitches, skeletons)}


def page_path(workspace: Path) -> Path:
    return workspace / "dashboard" / "index.html"


def _source(workspace: Path) -> str:
    """ページのもとになるもの（設定、解析の結果、入力、プログラム）が変われば変わる値。"""
    games = [d for d in sorted((workspace / "games").glob("*")) if d.is_dir()]
    found = hashlib.sha256()
    for folder in games:
        try:
            load_inputs(Workspace(folder))  # まだ取り込んでいない CSV があれば、先に入れる
        except TruthError as exc:
            found.update(str(exc).encode())  # 読めない入力も「変わった」と数える。理由は作るときに知らせる
    if (workspace / FILE).is_file():
        found.update((workspace / FILE).read_bytes())
    files = [f for d in games for f in (d / "config.json", d / "config.used.json", d / "detection" / "pitch-events.json",
                                        d / "reports" / AUTO_POINTS, *sorted((d / "pitches").glob("*/*.pose.json")))]
    for f in (*files, *sorted(p for p in Path(__file__).parent.iterdir() if p.is_file())):
        if f.is_file():
            stat = f.stat()
            found.update(f"{f.name}|{f.parent.name}|{stat.st_size}|{stat.st_mtime_ns}\n".encode())
    return found.hexdigest()


def is_stale(workspace: Path) -> bool:
    """ページを作った後に、もとになるものが変わったか。"""
    built = read_json(workspace / "dashboard" / "built.json")
    return built is None or built.get("source") != _source(workspace)


def stats_source() -> str:
    """HTML に埋め込む形の dashboard_stats.js。"""
    return Path(__file__).with_name("dashboard_stats.js").read_text(encoding="utf-8").replace("export const Stats", "const Stats", 1)


def write_dashboard(workspace: Path) -> tuple[Path, list[str]]:
    """作ったページと、config.json に pitchers が無くて省いた試合を返す。"""
    database, out = workspace / "cap.sqlite", workspace / "dashboard"
    source = _source(workspace)  # 作っている間に変わったら古いと分かるよう、先に取る
    _, skipped = build_database(workspace / "games", database)
    data = build_data(database, workspace / "games")
    if not data["pitches"]:
        raise TruthError("投球練習のほかに、集計できる球がありません")
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "dashboard.json", data, indent=None)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    path, fresh = page_path(workspace), out / "index.html.tmp"
    fresh.write_text(template.replace("__STATS__", stats_source()).replace("__DATA__", text), encoding="utf-8")
    os.replace(fresh, path)  # アプリで開いている間に作り直しても、書きかけを見せない
    write_json(out / "built.json", {"source": source})
    return path, skipped


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="dashboard", description="全試合の投球を、絞り込みのできる1つのページにまとめる")
    p.add_argument("--workspace", type=Path, default=Path("analysis-workspace"), help="games フォルダがある場所")
    try:
        path, skipped = write_dashboard(p.parse_args(argv).workspace)
    except (TruthError, ConfigError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    if skipped:
        print(f"config.json に pitchers が無いので入れなかった試合: {', '.join(skipped)}")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
