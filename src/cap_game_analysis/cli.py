"""analyze-game: 試合動画から投球区間・骨格・1球ごとの動画を作る。

    analyze-game --video match.mp4 --game-id 123 --config config.json --out analysis-workspace/games/123
    analyze-game --video match.mp4 --game-id 123 --out ... --stage pose     # その工程まで
    analyze-game --video match.mp4 --game-id 123 --out ... --stage verify   # 判定のしきい値を変えたとき（推論しない）
    analyze-game --video match.mp4 --game-id 123 --out ... --evaluate       # reports/truth.csv と比べる

入力の動画と設定が同じなら、済んだ工程と区間は再利用する（途中で止めても続きから動く）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .backends import BackendError, build_backend
from .config import ConfigError, load_config
from .pipeline import no_tick, run_detect, run_pose, run_render, run_verify
from .console import tolerate_unprintable
from .evaluate import TruthError, write_evaluation
from .form_report import write_report
from .inputs import truth_of
from .labeling import write_labeling_page
from .preview import write_preview
from .report import write_review, write_summary
from .video import VideoError, fingerprint, probe
from .workspace import Workspace, write_json

STAGES = ("detect", "pose", "verify", "render")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="analyze-game", description="試合動画から投球区間・骨格・1球ごとの動画を作る")
    p.add_argument("--video", required=True, type=Path, help="試合動画")
    p.add_argument("--game-id", required=True, help="scoresheet の試合 ID（照合で使う。今は記録だけ）")
    p.add_argument("--out", required=True, type=Path, help="作業フォルダ（例: analysis-workspace/games/<試合ID>）")
    p.add_argument("--config", type=Path, help="試合単位の設定（config.json）")
    p.add_argument("--camera-view", choices=("behind_pitcher", "behind_catcher", "side", "front", "other"))
    p.add_argument("--device", help="cpu か cuda（cuda:0 など）")
    p.add_argument("--inference-threads", type=int)
    p.add_argument("--ffmpeg-threads", type=int)
    p.add_argument("--stage", choices=STAGES, default="render", help="ここまで実行する（既定: render）")
    p.add_argument("--render-only-pitches", action="store_true", help="投球と判定した区間だけ動画を切り出す")
    p.add_argument("--evaluate", action="store_true", help="reports/truth.csv の正解と比べて精度を出す")
    p.add_argument("--preview", action="store_true",
                   help="解析せず、設定した範囲を動画に重ねた画像（reports/roi-preview.jpg）だけを作る")
    p.add_argument("--progress", action="store_true", help="進み具合を、1行に1つの JSON で標準出力に書く（アプリが使う）")
    return p.parse_args(argv)


def print_progress(stage: str, done: int, total: int) -> None:
    print(json.dumps({"stage": stage, "done": done, "total": total}), flush=True)


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    args = parse_args(argv)
    log = lambda message: print(message, file=sys.stderr, flush=True)  # noqa: E731
    tick = print_progress if args.progress else no_tick
    try:
        config = load_config(args.config, {
            "camera_view": args.camera_view,
            "runtime": {"device": args.device, "inference_threads": args.inference_threads,
                        "ffmpeg_threads": args.ffmpeg_threads},
        })
        info = probe(args.video)
        video_id = fingerprint(args.video)
        ws = Workspace(args.out)
        if args.preview:
            log(f"範囲の確認用の画像: {write_preview(info, config, ws.reports / 'roi-preview.jpg')}")
            return 0
        write_json(ws.root / "config.used.json", {"game_id": args.game_id, **config.to_dict()})
        log(f"動画: {info.width}x{info.height} {info.fps:.3f}fps {info.frame_count} フレーム（id {video_id}）")
        if config.roles.pitcher_roi is None or config.roles.batter_roi is None:
            log("注意: roles.pitcher_roi / roles.batter_roi が未指定です。未指定の役割は骨格を取りません")
        backend_holder: dict = {}

        def factory():
            backend_holder["b"] = backend_holder.get("b") or build_backend(config.models, config.runtime)
            return backend_holder["b"]

        stages = [run_detect(info, video_id, config, ws, log, tick)]
        if STAGES.index(args.stage) >= 1:
            stages.append(run_pose(info, video_id, config, ws, factory, log, tick))
        if STAGES.index(args.stage) >= 2:
            stages.append(run_verify(info, video_id, config, ws, log))
            write_review(ws)
            write_labeling_page(ws)
            write_report(ws)
        if STAGES.index(args.stage) >= 3:
            stages.append(run_render(info, config, ws, log, args.render_only_pitches, tick))
        backend = backend_holder["b"].describe() if "b" in backend_holder else None
        video = {"path": str(args.video), "id": video_id, "fps": info.fps, "frames": info.frame_count,
                 "width": info.width, "height": info.height, "game_id": args.game_id}
        summary = write_summary(ws, stages, backend, video)
        if args.evaluate:
            path = write_evaluation(ws, truth_of(ws))
            result = json.loads(path.read_text(encoding="utf-8"))
            log("評価: " + "、".join(f"{k}={result[k]}" for k in (
                "labelled", "precision", "recall_of_verify", "recall_of_detection", "recall_end_to_end", "f1")))
        log(f"完了: {summary}")
        return 0
    except (ConfigError, VideoError, BackendError, TruthError) as exc:
        log(f"エラー: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
