"""本番と同じ条件で採点する。リリース後の全コマ（捕球後なども含む）で検出し、読み取った位置と比べる。

    .venv/Scripts/python scripts/score_track.py --out <試合の作業フォルダ> --video <動画> --model <cap.onnx> --save <結果.json>

--model には、その試合の体育館を学習に使っていないモデルを渡す。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from cap_game_analysis.cap_dataset import REGION, crop, region_origin
from cap_game_analysis.cap_detector import EDGE, FIRST, LAST, YoloxCapDetector, prepare
from cap_game_analysis.config import RuntimeConfig
from cap_game_analysis.course import read_points
from cap_game_analysis.course_rows import marks_of
from cap_game_analysis.pitches import iter_pitches
from cap_game_analysis.video import iter_picked, probe
from cap_game_analysis.workspace import Workspace, write_json


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--video", type=Path, required=True)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--save", type=Path, required=True)
    p.add_argument("--device", default="cuda")
    args = p.parse_args()
    ws, info = Workspace(args.out), probe(args.video)
    left, top = region_origin(marks_of(ws), (info.width, info.height))
    truth, pace = read_points(ws.reports / "cap-points.csv"), info.fps / 30
    step = max(1, round(pace))
    releases = {q.pitch_id: q.release.frame for q in iter_pitches(ws) if q.release.frame is not None}
    offsets = list(range(round(FIRST * pace), round(LAST * pace) + 1, step))
    wanted = {r + k + d for r in releases.values() for k in offsets for d in (-step, 0, step)}
    frames = {i: crop(f, left - EDGE, top - EDGE, REGION + 2 * EDGE) for i, f in iter_picked(info, wanted, 3)}
    detector = YoloxCapDetector(args.model, RuntimeConfig(device=args.device))
    result = {}
    for pid, release in releases.items():
        usable = [k for k in offsets if all(release + k + d in frames for d in (-step, 0, step))]
        found = []
        for k in usable:
            x, y, s = detector([prepare(frames, release + k, step, (EDGE, EDGE))])[0]
            found.append([release + k, x + left, y + top, s])
        result[pid] = {"release": release, "found": found, "truth": [[f, *xy] for f, xy in truth.get(pid, {}).items()]}
    write_json(args.save, {"game": ws.root.name, "fps": info.fps, "step": step, "pitches": result})
    near = [np.hypot(f[1] - t[1], f[2] - t[2]) <= 6 for r in result.values() for t in r["truth"] for f in r["found"] if f[0] == t[0]]
    print(ws.root.name, "球", len(result), "比べたコマ", len(near), "1位が正しい", f"{np.mean(near):.1%}", json.dumps(detector.info))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
