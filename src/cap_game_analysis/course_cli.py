"""コースとフォームの関係を調べる。

    cap-sheet     --video C1516.MP4 --out analysis-workspace/games/c1516   # 1. 読み取り用の画像を作る
    （画像からキャップの位置を読み、reports/cap-points.csv に書く。人でも、画像を読めるモデルでもよい）
    course-report --out analysis-workspace/games/c1516                     # 2. reports/course.csv と course.html を作る
    course-report --workspace analysis-workspace                           # 3. 読み終えた全試合を合わせ、course/ に作る
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .config import ConfigError, MarksConfig
from .console import tolerate_unprintable
from .course import AUTO_POINTS, COURSE_VERSION, METRICS, READ_POINTS, SWEEP_FRACTION, correlation, read_all_points, relate
from .course_page import render
from .course_rows import CHECK_FRACTIONS, CHECK_SHIFTS, PRACTICE, build_rows, load_setup, marks_of
from .evaluate import TruthError, read_events
from .pitches import game_config, iter_pitches
from .video import VideoError, fingerprint, iter_picked, probe
from .workspace import Workspace, write_json

FIRST, LAST, COLUMNS = 7, 18, 4
"""画像に並べるコマ（リリースからのフレーム数、30fps の場合）"""
SIDE, ABOVE, BELOW = 2.6, 3.9, 0.1
"""切り出す範囲。ベースの中心からの横幅と、上下の高さ（ベースの幅に対する比）"""
TILE_WIDTH = 437
LABELS = {key: label for key, label, _ in METRICS}


def _tile(frame: np.ndarray, marks: MarksConfig, label: str) -> np.ndarray:
    """目盛りの数字は、元の動画での位置（px）。"""
    height, width = frame.shape[:2]
    (left, y_left), (right, y_right) = marks.plate
    unit, center, base = (right - left) * width, (left + right) / 2 * width, (y_left + y_right) / 2 * height
    x0, x1 = max(0, round(center - SIDE * unit)), min(width, round(center + SIDE * unit))
    y0, y1 = max(0, round(base - ABOVE * unit)), min(height, round(base + BELOW * unit))
    scale = TILE_WIDTH / (x1 - x0)
    tile = cv2.resize(frame[y0:y1, x0:x1], (TILE_WIDTH, max(1, round((y1 - y0) * scale))), interpolation=cv2.INTER_CUBIC)
    step = max(10, round(unit * 0.6 / 10) * 10)
    for x in range((x0 // step + 1) * step, x1, step):
        at = round((x - x0) * scale)
        cv2.line(tile, (at, 0), (at, 5), (0, 255, 255), 1)
        cv2.putText(tile, str(x), (at - 12, 16), 0, 0.36, (0, 255, 255), 1, cv2.LINE_AA)
    for y in range((y0 // step + 1) * step, y1, step):
        at = round((y - y0) * scale)
        cv2.line(tile, (0, at), (5, at), (0, 255, 255), 1)
        cv2.putText(tile, str(y), (7, at + 4), 0, 0.36, (0, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(tile, label, (TILE_WIDTH - 80, tile.shape[0] - 8), 0, 0.6, (0, 0, 255), 2, cv2.LINE_AA)
    tile[0], tile[:, 0] = 0, 0
    return tile


def _write_sheet(path: Path, tiles: list[np.ndarray]) -> None:
    blank = np.zeros_like(tiles[0])
    padded = tiles + [blank] * (-len(tiles) % COLUMNS)
    image = np.vstack([np.hstack(padded[i:i + COLUMNS]) for i in range(0, len(padded), COLUMNS)])
    ok, data = cv2.imencode(".png", image)
    if not ok:
        raise VideoError(f"画像を書けません: {path}")
    path.write_bytes(data.tobytes())


def make_sheets(ws: Workspace, video: Path, log: Callable[[str], None], missing: bool = False) -> Path:
    marks = marks_of(ws)
    if fingerprint(video) != read_events(ws)["video_id"]:
        raise VideoError(f"解析したときと違う動画です: {video}")
    info = probe(video)
    pace = info.fps / 30
    pitches = [p for p in iter_pitches(ws) if p.release.frame is not None and p.outcome != PRACTICE]
    known = read_all_points(ws.reports) if missing else {}
    chosen = [p for p in pitches if p.pitch_id not in known]
    wanted: dict[int, list[str]] = {}
    for p in chosen:
        for k in range(FIRST, LAST + 1):
            wanted.setdefault(p.release.frame + round(k * pace), []).append(p.pitch_id)
    directory = ws.reports / "cap-sheets"
    directory.mkdir(parents=True, exist_ok=True)
    tiles: dict[str, list[np.ndarray]] = {p.pitch_id: [] for p in chosen}
    for index, frame in iter_picked(info, wanted, game_config(ws).runtime.ffmpeg_threads):
        for pid in wanted[index]:
            tiles[pid].append(_tile(frame, marks, str(index)))
    for pid, own in tiles.items():
        if own:
            _write_sheet(directory / f"{pid}.png", own)
            log(f"sheet: {pid}")
    write_json(directory / "index.json", {"width": info.width, "height": info.height, "fps": info.fps,
                                          "pitches": {p.pitch_id: {"release_frame": p.release.frame} for p in pitches}})
    return directory


def _course(rows: list[dict], shift: int = 0) -> dict[str, np.ndarray]:
    return {axis: np.array([np.nan if r["courses"][shift] is None else r["courses"][shift][i] for r in rows], dtype=float)
            for i, axis in enumerate(("x", "z"))}


def _metrics(rows: list[dict], fraction: float = SWEEP_FRACTION) -> dict[str, np.ndarray]:
    return {k: np.array([np.nan if r["values"][fraction][k] is None else r["values"][fraction][k] for r in rows], dtype=float)
            for k in LABELS}


def _error(rows: list[dict], metric: str) -> float | None:
    """リリースが1コマずれたときの、数値の変化の中央値。リリースの検出には±1コマの誤差がある。"""
    changes = [max(moved) for r in rows if (own := r["values"][SWEEP_FRACTION][metric]) is not None
               and (moved := [abs(m[metric] - own) for m in r["moved"] if m[metric] is not None])]
    return float(np.median(changes)) if changes else None


def _spread(values: np.ndarray, games: np.ndarray) -> float:
    """球ごとのばらつき。試合の間の差は含めない。"""
    apart = [values[at] - np.nanmean(values[at]) for g in np.unique(games) if not np.isnan(values[at := games == g]).all()]
    return float(np.nanstd(np.concatenate(apart))) if apart else float("nan")


def analyze(rows: list[dict]) -> list[dict]:
    """1人の投手について、球種ごとの関係を出す。球種で姿勢もコースも違うので、混ぜない。

    カメラの位置も床の印の読み方も試合で違うので、複数の試合があっても、比べるのは同じ試合の球どうしに限る。
    """
    result = []
    for kind in sorted({r["pitch_type"] for r in rows}, key=lambda t: -sum(r["pitch_type"] == t for r in rows)):
        own = [r for r in rows if r["pitch_type"] == kind]
        metrics, course, sides = _metrics(own), _course(own), np.array([f"{r['game']}/{r['side']}" for r in own])
        games = np.array([r["game"] for r in own])
        variants = [(metrics, _course(own, s)) for s in CHECK_SHIFTS] + [(_metrics(own, f), course) for f in CHECK_FRACTIONS]
        table = []
        for r in relate(metrics, course, games):
            tried = [correlation(m[r.metric], c[r.axis], games) for m, c in variants]
            error, spread = _error(own, r.metric), _spread(metrics[r.metric], games)
            table.append({**asdict(r), "within_side": round(correlation(metrics[r.metric], course[r.axis], sides), 3),
                          "range": [round(min(r.r, *tried), 3), round(max(r.r, *tried), 3)],
                          "spread": round(spread, 4), "error": None if error is None else round(error, 4),
                          "reliable": error is not None and error < spread})
        result.append({"type": kind, "count": len(own), "table": table})
    return result


def _write_csv(path: Path, rows: list[dict]) -> None:
    same = ["game", "pitch_id", "pitcher", "pitch_type", "outcome", "side", "extended", "bounced", "in_zone"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, [*same, "course_x_m", "course_z_m", *LABELS])
        writer.writeheader()
        for r in rows:
            x, z = r["courses"][0] or ("", "")
            values = r["values"][SWEEP_FRACTION]
            writer.writerow({**{k: r[k] for k in same}, "course_x_m": x, "course_z_m": z,
                             **{k: round(v, 4) for k, v in values.items() if v is not None}})


def write_report(ws: Workspace) -> Path:
    rows = build_rows(ws)
    _write_csv(ws.reports / "course.csv", rows)
    names = list(dict.fromkeys(r["pitcher"] for r in rows))
    pitchers = [(name, own := [r for r in rows if r["pitcher"] == name], analyze(own)) for name in names]
    write_json(ws.reports / "course.json", {"course_version": COURSE_VERSION, "camera": asdict(load_setup(ws).camera),
                                            "pitchers": {n: a for n, _, a in pitchers}})
    path = ws.reports / "course.html"
    path.write_text(render(ws.root.name, pitchers, SWEEP_FRACTION), encoding="utf-8")
    return path


def write_pooled(workspace: Path) -> Path:
    """cap-points.csv がある全試合を合わせる。別の試合の投手は、config.json の person が同じなら1人とみなす。"""
    games = [Workspace(d) for d in sorted((workspace / "games").glob("*"))
             if any((d / "reports" / name).is_file() for name in (READ_POINTS, AUTO_POINTS))]
    if not games:
        raise TruthError(f"cap-points.csv がある試合がありません: {workspace / 'games'}")
    rows = [r for ws in games for r in build_rows(ws)]
    out = workspace / "course"
    out.mkdir(parents=True, exist_ok=True)
    _write_csv(out / "course.csv", rows)
    pitchers = []
    for person in dict.fromkeys(r["person"] for r in rows):
        own = [r for r in rows if r["person"] == person]
        names = dict.fromkeys(r["pitcher"] for r in own)
        pitchers.append((person, "・".join(names), own, analyze(own)))
    write_json(out / "course.json", {"course_version": COURSE_VERSION, "games": [ws.root.name for ws in games],
                                     "pitchers": {person: a for person, _, _, a in pitchers}})
    path = out / "course.html"
    path.write_text(render(f"{len(games)}試合", [p[1:] for p in pitchers], SWEEP_FRACTION), encoding="utf-8")
    return path


def _run(action: Callable[[], Path]) -> int:
    try:
        print(action())
        return 0
    except (TruthError, ConfigError, VideoError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


def sheet_main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="cap-sheet", description="キャップの位置を読むための、目盛り付きの画像を作る")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    p.add_argument("--video", required=True, type=Path, help="元の試合動画")
    p.add_argument("--missing", action="store_true", help="track-cap でも読み取りでも、まだ位置が分からない球だけ作る")
    args = p.parse_args(argv)
    return _run(lambda: make_sheets(Workspace(args.out), args.video, lambda m: print(m, file=sys.stderr, flush=True), args.missing))


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="course-report", description="コースとフォームの関係を集計する")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--out", type=Path, help="analyze-game の作業フォルダ（1試合）")
    which.add_argument("--workspace", type=Path, help="games フォルダがある場所（読み終えた全試合を合わせる）")
    args = p.parse_args(argv)
    return _run(lambda: write_pooled(args.workspace) if args.workspace else write_report(Workspace(args.out)))


if __name__ == "__main__":
    raise SystemExit(main())
