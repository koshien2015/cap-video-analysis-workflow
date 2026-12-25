"""学習済みのキャップ検出モデルを、学習に使っていない試合で採点する。

    .venv-train/Scripts/python scripts/score_cap.py --model <cap.pth> --data analysis-workspace/cap-dataset-holdout/<試合>.npz
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
import train_cap

from cap_game_analysis.cap_path import fit_path


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--data", type=Path, nargs="+", required=True)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    saved = torch.load(args.model, map_location="cpu", weights_only=True)
    if overlap := {q.stem for q in args.data} & set(saved["games"]):
        p.error(f"学習に使った試合では採点しません: {sorted(overlap)}")
    size = saved.get("size", "s")
    model = train_cap.build_model(train_cap.ROOT / "models" / f"yolox_{size}.pth", size)
    model.load_state_dict(saved["model"])
    model.cuda().eval()
    report = {"model": str(args.model), "trained_on": saved["games"], "games": {}}
    for path in args.data:
        g = train_cap.load(path, saved["input"])
        found = train_cap.detect(model, {k: g[k].cuda() for k in ("images", "caps", "centers", "sizes")} | {"kind": saved["input"]})
        truth = (g["centers"] - train_cap.MARGIN).numpy()
        caps, pitches = g["caps"].numpy(), defaultdict(list)
        for i in np.flatnonzero(caps):
            pitches[str(g["pitches"][i])].append(i)
        rows = {}
        for pid, index in pitches.items():
            chosen = fit_path([(int(g["frames"][i]), *found[i]) for i in index])
            errors = {i: float(np.hypot(*(np.array(chosen[int(g["frames"][i])]) - truth[i]))) for i in index if int(g["frames"][i]) in chosen}
            hit = [e for e in errors.values() if e <= train_cap.RADIUS]
            rows[pid] = {"caps": len(index), "hit": len(hit), "wrong": len(errors) - len(hit), "missed": len(index) - len(errors),
                         "top1": int(sum(np.hypot(found[i][0] - truth[i][0], found[i][1] - truth[i][1]) <= train_cap.RADIUS for i in index)),
                         "median_error_px": round(float(np.median(hit)), 2) if hit else None}
        total = {k: sum(r[k] for r in rows.values()) for k in ("caps", "hit", "wrong", "missed", "top1")}
        empty = [found[i][2] for i in np.flatnonzero(~caps)]
        report["games"][path.stem] = {"total": total, "pitches": rows, "empty": len(empty), "false_alarm_0.5": int(sum(s >= 0.5 for s in empty))}
        print(path.stem, json.dumps(total), f"誤検出(0.5) {report['games'][path.stem]['false_alarm_0.5']}/{len(empty)}")
        for pid, r in rows.items():
            print(" ", pid, r)
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
