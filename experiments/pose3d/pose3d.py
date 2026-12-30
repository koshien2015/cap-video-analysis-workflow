"""単眼3D姿勢推定の実験のコマンド。

    uv run --no-sync --project experiments/pose3d python experiments/pose3d/pose3d.py fetch
    uv run --no-sync --project experiments/pose3d python experiments/pose3d/pose3d.py check-env --device cuda
    uv run --no-sync --project experiments/pose3d python experiments/pose3d/pose3d.py infer --game c1516 --pitch pitch-0001 --device cuda
    uv run --no-sync --project experiments/pose3d python experiments/pose3d/pose3d.py compare --game c1516 --stretch 1 2 3 --device cuda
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
from cap_game_analysis.keyframes import find_release, fixed_release, home_direction  # noqa: E402
from cap_game_analysis.pitches import game_config  # noqa: E402
from cap_game_analysis.pose3d.lifting import LiftError  # noqa: E402
from cap_game_analysis.pose3d.quality import METRICS, QUALITY_VERSION, measure, summarize  # noqa: E402
from cap_game_analysis.pose3d.run import Lifter, Result, infer_pitch  # noqa: E402
from cap_game_analysis.pose3d.targets import read_targets  # noqa: E402
from cap_game_analysis.pose3d.viewer import record_failure, write_view  # noqa: E402
from cap_game_analysis.posetrack import from_pose_json  # noqa: E402
from cap_game_analysis.workspace import Workspace, read_json, write_json  # noqa: E402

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


def _infer(ws: Workspace, pitch_id: str, lifter: Lifter, stretch: int, device: str, load: float) -> tuple[Result, float]:
    if device.startswith("cuda"):
        torch.cuda.reset_peak_memory_stats()
    try:
        result, seconds = _timed(lambda: infer_pitch(ws, pitch_id, lifter, stretch))
    except LiftError as exc:
        record_failure(ws, pitch_id, lifter.describe()["id"], stretch, str(exc))
        raise
    if not result.cached:
        write_json(result.path.with_name("run.json"), {
            "device": device, "torch": torch.__version__, "frames": len(result.document["frames"]),
            "load_sec": load, "pitch_sec": seconds, "peak_gpu_memory_mb": _peak_mb(device),
        })
    return result, seconds


def infer(args: argparse.Namespace) -> int:
    lifter, load = _timed(lambda: BACKENDS[args.backend](args.models, args.device))
    ws, failed = Workspace(args.workspace / "games" / args.game), 0
    for pitch_id in args.pitch:
        try:
            result, seconds = _infer(ws, pitch_id, lifter, args.stretch, args.device, load)
        except LiftError as exc:
            print(f"失敗: {exc}", file=sys.stderr)
            failed += 1
            continue
        print(f"{pitch_id}: {'保存済み' if result.cached else f'推定 {seconds:.2f}秒'} {result.path}")
    return 1 if failed else 0


def compare(args: argparse.Namespace) -> int:
    """投球の全部を、引き伸ばしを変えて推定し、リリース付近の信頼性を並べる。"""
    lifter, load = _timed(lambda: BACKENDS[args.backend](args.models, args.device))
    ws = Workspace(args.workspace / "games" / args.game)
    targets, direction, runs = read_targets(ws), home_direction(game_config(ws).roles), []
    for stretch in args.stretch:
        rows, failed, unknown = {}, {}, []
        for pitch_id, fix in targets.items():
            try:
                result, _ = _infer(ws, pitch_id, lifter, stretch, args.device, load)
            except LiftError as exc:
                failed[pitch_id] = str(exc)
                continue
            track = from_pose_json(read_json(ws.pitch_dir(pitch_id) / "pitcher.pose.json"))
            release = find_release(track, direction) if fix is None else fixed_release(track, direction, fix)
            if release.frame is None or release.throwing_hand is None:
                unknown.append(pitch_id)
            else:
                rows[pitch_id] = measure(result.document, track, release.frame, release.throwing_hand)
        summary = summarize([*rows.values()]) if rows else {}
        runs.append({"stretch": stretch, "summary": summary, "failed": failed, "no_release": unknown, "rows": rows})
        print(f"{stretch}倍: " + "、".join(f"{k} {v['median']}（sd {v['sd']}、{v['n']}球）" for k, v in summary.items()))
    path = ws.reports / "pose3d-compare.json"
    write_json(path, {"version": QUALITY_VERSION, "metrics": METRICS, "backend": lifter.describe(), "pitches": len(targets), "runs": runs})
    print(f"書き出しました: {path}")
    return 1 if any(r["failed"] for r in runs) else 0


def view(args: argparse.Namespace) -> int:
    print(f"ブラウザで開いてください: {write_view(Workspace(args.workspace / 'games' / args.game))}")
    return 0


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="pose3d", description="単眼の映像からの3D姿勢推定を試す（研究・検証用）")
    sub = p.add_subparsers(dest="command", required=True)
    commands = {name: sub.add_parser(name, help=text) for name, text in (
        ("fetch", "モデルを取得する"), ("check-env", "モデルを動かせるかを確かめる"), ("infer", "投球を推定する"),
        ("compare", "投球の全部を、引き伸ばしを変えて比べる"),
        ("view", "映像と見比べるページを作る"))}
    for name, q in commands.items():
        if name != "view":
            q.add_argument("--backend", choices=sorted(BACKENDS), default="motionbert-lite")
            q.add_argument("--models", type=Path, default=motionbert.default_folder(), help="モデルの置き場所")
        if name not in ("fetch", "view"):
            q.add_argument("--device", required=True, help="cuda か cpu。自動では切り替えない")
        if name in ("infer", "compare", "view"):
            q.add_argument("--workspace", type=Path, default=ROOT / "analysis-workspace")
            q.add_argument("--game", required=True, help="games の下の映像のフォルダ名")
    commands["infer"].add_argument("--pitch", nargs="+", required=True, metavar="pitch-NNNN")
    commands["infer"].add_argument("--stretch", type=int, default=1, help="時間を引き伸ばす倍率")
    commands["compare"].add_argument("--stretch", type=int, nargs="+", default=[1, 2, 3])
    args = p.parse_args(argv)
    try:
        if args.command == "fetch":
            motionbert.fetch(args.models)
            print(f"モデルを置きました: {args.models}")
            return 0
        return {"check-env": check_env, "infer": infer, "compare": compare, "view": view}[args.command](args)
    except (motionbert.BackendError, ModelError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
