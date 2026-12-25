"""体育館を1つずつ抜いて学習し、抜いた体育館で採点する。

    uv run --project training python training/cross_check.py --out analysis-workspace/cap-detector/試した名前 --stretch

どの試合がどの体育館かは gyms.json に書く。--out と --gyms と --dataset のほかの引数は、train_cap.py に渡す。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def splits(gyms: dict[str, list[str]], games: list[str]) -> dict[str, list[str]]:
    """体育館ごとに、学習から抜く試合を返す。どの体育館か分からない試合があれば止める。"""
    listed = [g for own in gyms.values() for g in own]
    if twice := sorted({g for g in listed if listed.count(g) > 1}):
        raise ValueError(f"2つの体育館に入っている試合があります: {twice}")
    if unknown := sorted(set(games) - set(listed)):
        raise ValueError(f"体育館が分からない試合があります。gyms.json に足してください: {unknown}")
    found = {name: [g for g in own if g in games] for name, own in gyms.items()}
    found = {name: own for name, own in found.items() if own}
    if len(found) < 2:
        raise ValueError("体育館が2つ以上要ります")
    return found


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", type=Path, default=HERE.parent / "analysis-workspace" / "cap-dataset")
    p.add_argument("--gyms", type=Path, default=HERE / "gyms.json")
    p.add_argument("--out", type=Path, required=True)
    args, rest = p.parse_known_args()
    try:
        found = splits(json.loads(args.gyms.read_text(encoding="utf-8")), [q.stem for q in args.dataset.glob("*.npz")])
    except ValueError as exc:
        p.error(str(exc))
    for name, held in found.items():
        print(f"== {name} を抜いて学習: {held}", flush=True)
        subprocess.run([sys.executable, str(HERE / "train_cap.py"), "--dataset", str(args.dataset), "--out", str(args.out / name),
                        *rest, "--hold", *held], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
