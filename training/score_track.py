"""本番と同じ条件で採点する。リリース後の全コマ（捕球後なども含む）で検出し、読み取った位置と比べる。

    uv run --no-sync python training/score_track.py --out <試合の作業フォルダ> --video <動画> --model <cap.onnx> ... --save <結果を置くフォルダ>

--model には、その試合の体育館を学習に使っていないモデルを渡す。複数渡すと、動画を1回読むだけで比べる。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from cap_game_analysis.cap_dataset import crop, region_of
from cap_game_analysis.cap_detector import FIRST, LAST, YoloxCapDetector, candidates
from cap_game_analysis.cap_path import fit_path
from cap_game_analysis.config import RuntimeConfig
from cap_game_analysis.course import position_at
from cap_game_analysis.course_rows import marks_of
from cap_game_analysis.inputs import load_inputs
from cap_game_analysis.pitches import iter_pitches
from cap_game_analysis.video import iter_picked, probe
from cap_game_analysis.workspace import Workspace, write_json

RADIUS = 6.0
ARRIVAL_SECONDS = 0.5
"""コースを比べる時刻（リリースから）"""


def summarize(pitches: dict, fps: float) -> dict:
    total = dict.fromkeys(("frames", "top1", "pitches", "no_path", "path_hit", "path_wrong", "courses", "course_ok", "course_wrong"), 0)
    for p in pitches.values():
        release, truth = p["release"], {f: (x, y) for f, x, y in p["truth"]}
        if not truth:
            continue
        path = {release + int(k): xy for k, xy in fit_path([tuple(c) for c in p["found"]]).items()}
        near = {release + k: np.hypot(x - truth[release + k][0], y - truth[release + k][1]) <= RADIUS for k, x, y, _ in p["found"] if release + k in truth}
        errors = [np.hypot(path[f][0] - x, path[f][1] - y) for f, (x, y) in truth.items() if f in path]
        total["frames"] += len(truth)
        total["top1"] += int(sum(near.values()))
        total["pitches"] += 1
        total["no_path"] += not path
        total["path_hit"] += int(sum(e <= RADIUS for e in errors))
        total["path_wrong"] += int(sum(e > RADIUS for e in errors))
        arrival = release + round(ARRIVAL_SECONDS * fps)
        if right := position_at(truth, arrival):
            total["courses"] += 1
            if at := position_at(path, arrival):
                total["course_ok" if np.hypot(at.x - right.x, at.y - right.y) <= RADIUS else "course_wrong"] += 1
    return total


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--video", type=Path, required=True)
    p.add_argument("--model", type=Path, nargs="+", required=True)
    p.add_argument("--save", type=Path, required=True)
    p.add_argument("--device", default="cuda")
    args = p.parse_args()
    ws, info = Workspace(args.out), probe(args.video)
    left, top, side = region_of(marks_of(ws), (info.width, info.height))
    truth, pace = load_inputs(ws).points, info.fps / 30
    step = max(1, round(pace))
    releases = {q.pitch_id: q.release.frame for q in iter_pitches(ws) if q.release.frame is not None}
    window = range(round(FIRST * pace) - step, round(LAST * pace) + step + 1)
    frames = {i: crop(f, left, top, side) for i, f in iter_picked(info, {r + k for r in releases.values() for k in window}, 3)}
    args.save.mkdir(parents=True, exist_ok=True)
    for path in args.model:
        detector = YoloxCapDetector(path, RuntimeConfig(device=args.device))
        result = {}
        for pid, release in releases.items():
            own = {k: frames[release + k] for k in window if release + k in frames}
            found = [(k, x + left, y + top, s) for k, x, y, s in candidates(own, (0, 0, side), info.fps, detector)]
            result[pid] = {"release": release, "found": found, "truth": [[f, *xy] for f, xy in truth.get(pid, {}).items()]}
        total = summarize(result, info.fps)
        write_json(args.save / f"{path.parent.name}.{ws.root.name}.json",
                   {"game": ws.root.name, "model": str(path), "detector": detector.info, "fps": info.fps, "region": [left, top, side], "total": total, "pitches": result})
        print(ws.root.name, path.parent.name, total, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
