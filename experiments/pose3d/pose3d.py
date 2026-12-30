"""単眼3D姿勢推定の実験のコマンド。

    uv run --no-sync --project experiments/pose3d python experiments/pose3d/pose3d.py fetch
    uv run --no-sync --project experiments/pose3d python experiments/pose3d/pose3d.py check-env --device cuda
    uv run --no-sync --project experiments/pose3d python experiments/pose3d/pose3d.py infer --game c1516 --pitch pitch-0001 --device cuda
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import torch  # noqa: E402

import motionbert  # noqa: E402
from cap_game_analysis.cap_model import ModelError  # noqa: E402
from cap_game_analysis.console import tolerate_unprintable  # noqa: E402
from cap_game_analysis.pose3d.lifting import LiftError  # noqa: E402
from cap_game_analysis.pose3d.run import Lifter, infer_pitch  # noqa: E402
from cap_game_analysis.workspace import Workspace, write_json  # noqa: E402

BACKENDS: dict[str, Callable[[Path, str], Lifter]] = {"motionbert-lite": motionbert.MotionBertLite}


def _timed(action):
    start = time.perf_counter()
    value = action()
    return value, round(time.perf_counter() - start, 4)


def _peak_mb(device: str) -> float | None:
    return round(torch.cuda.max_memory_allocated() / 2**20, 1) if device.startswith("cuda") else None


def check_env(args: argparse.Namespace) -> int:
    lifter, load = _timed(lambda: BACKENDS[args.backend](args.models, args.device))
    lifter.infer(np.zeros((8, 17, 3), np.float32))
    print(f"{args.backend} を {args.device} で動かせます（torch {torch.__version__}、読み込み {load:.1f}秒）")
    return 0


def infer(args: argparse.Namespace) -> int:
    lifter, load = _timed(lambda: BACKENDS[args.backend](args.models, args.device))
    ws, failed = Workspace(args.workspace / "games" / args.game), 0
    for pitch_id in args.pitch:
        if args.device.startswith("cuda"):
            torch.cuda.reset_peak_memory_stats()
        try:
            result, seconds = _timed(lambda: infer_pitch(ws, pitch_id, lifter))
        except LiftError as exc:
            print(f"失敗: {exc}", file=sys.stderr)
            failed += 1
            continue
        if not result.cached:
            write_json(result.path.with_name("run.json"), {
                "device": args.device, "torch": torch.__version__, "frames": len(result.document["frames"]),
                "load_sec": load, "pitch_sec": seconds, "peak_gpu_memory_mb": _peak_mb(args.device),
            })
        print(f"{pitch_id}: {'保存済み' if result.cached else f'推定 {seconds:.2f}秒'} {result.path}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="pose3d", description="単眼の映像からの3D姿勢推定を試す（研究・検証用）")
    sub = p.add_subparsers(dest="command", required=True)
    for name, text in (("fetch", "モデルを取得する"), ("check-env", "モデルを動かせるかを確かめる"), ("infer", "投球を推定する")):
        q = sub.add_parser(name, help=text)
        q.add_argument("--backend", choices=sorted(BACKENDS), default="motionbert-lite")
        q.add_argument("--models", type=Path, default=motionbert.default_folder(), help="モデルの置き場所")
        if name != "fetch":
            q.add_argument("--device", required=True, help="cuda か cpu。自動では切り替えない")
    q.add_argument("--workspace", type=Path, default=ROOT / "analysis-workspace")
    q.add_argument("--game", required=True, help="games の下の映像のフォルダ名")
    q.add_argument("--pitch", nargs="+", required=True, metavar="pitch-NNNN")
    args = p.parse_args(argv)
    try:
        if args.command == "fetch":
            motionbert.fetch(args.models)
            print(f"モデルを置きました: {args.models}")
            return 0
        return check_env(args) if args.command == "check-env" else infer(args)
    except (motionbert.BackendError, ModelError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
