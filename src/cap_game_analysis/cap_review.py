"""アプリのキャップの画面に要るもの。軌道を求めるときに、読み取るための拡大画像も切り出しておく。"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Mapping

import numpy as np

from .cap_detector import FIRST, LAST
from .config import MarksConfig
from .course import AUTO_POINTS, MAX_EXTEND_FRAMES, read_points
from .evaluate import read_events
from .game_setup import game_of
from .inputs import load_inputs, load_video, prepare_inputs, true_pitch_ids
from .keyframes import home_direction
from .pitches import game_config, read_fixes, release_of
from .posetrack import from_pose_json
from .video import write_jpeg
from .workspace import Workspace, read_json, write_json

FOLDER, INDEX = "cap-frames", "index.json"
SIDE, ABOVE, BELOW = 2.6, 3.9, 0.1
"""切り出す範囲。ベースの中心からの横幅と、上下の高さ（ベースの幅に対する比）"""
QUALITY = 92

View = tuple[int, int, int, int]
"""元の動画での左、上、幅、高さ（px）"""


def view_of(marks: MarksConfig, width: int, height: int) -> View:
    (left, y_left), (right, y_right) = marks.plate
    unit, center, base = (right - left) * width, (left + right) / 2 * width, (y_left + y_right) / 2 * height
    x0, x1 = max(0, round(center - SIDE * unit)), min(width, round(center + SIDE * unit))
    y0, y1 = max(0, round(base - ABOVE * unit)), min(height, round(base + BELOW * unit))
    return x0, y0, x1 - x0, y1 - y0


def write_frames(ws: Workspace, pid: str, release: int, frames: Mapping[int, np.ndarray], view: View, fps: float) -> list[int]:
    """frames の番号はリリースを 0 としたフレーム数。書いたコマの、元の動画での番号を返す。"""
    folder, (x, y, w, h), written = ws.reports / FOLDER / pid, view, []
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    for k in range(FIRST, LAST + 1):
        offset = round(k * fps / 30)
        if offset in frames:
            write_jpeg(folder / f"{release + offset}.jpg", frames[offset][y:y + h, x:x + w], QUALITY)
            written.append(release + offset)
    return written


def write_index(ws: Workspace, view: View, pitches: dict[str, dict]) -> None:
    write_json(ws.reports / FOLDER / INDEX, {"view": view, "pitches": pitches})


def sheet(workspace: Path, game: str, model: Path) -> dict:
    """読み取った位置は渡さない。アプリが inputs.sqlite から読む。"""
    ws = game_of(workspace, game)
    prepare_inputs(ws)
    data, config, results = read_events(ws), game_config(ws), load_inputs(ws).results
    index, video = read_json(ws.reports / FOLDER / INDEX) or {}, load_video(ws)
    auto = ws.reports / AUTO_POINTS
    found = read_points(auto) if auto.is_file() else {}
    fixes, direction, pitches = read_fixes(ws, data["events"]), home_direction(config.roles), []
    for pid in true_pitch_ids(ws, data["events"]):
        if pid in results and results[pid].outcome == "no_batter":
            continue
        pose = read_json(ws.pitch_dir(pid) / "pitcher.pose.json")
        release = release_of(from_pose_json(pose), direction, fixes.get(pid)).frame if pose else None
        cut = index.get("pitches", {}).get(pid)
        pitches.append({
            "id": pid, "release": release,
            "arrival": None if release is None or config.marks is None else release + round(config.marks.arrival_sec * data["fps"]),
            "frames": cut["frames"] if cut else [], "moved": bool(cut) and cut["release"] != release,
            "auto": [{"frame": frame, "x": x, "y": y} for frame, (x, y) in sorted(found.get(pid, {}).items())]})
    return {"game": game, "placed": config.marks is not None, "video": video is not None and Path(video.path).is_file(),
            "model": model.is_file(), "tracked": bool(index), "view": index.get("view"), "extend": MAX_EXTEND_FRAMES, "pitches": pitches}
