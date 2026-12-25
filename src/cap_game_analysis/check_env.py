"""check-env: この PC で解析を動かせるかを、実際にモデルを動かして確かめる。

    check-env                  # CPU
    check-env --device cuda:0  # NVIDIA GPU

初回は重みを取得するので、ネットワークが要る。
"""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
import time
from typing import Callable

import numpy as np

from .backends import BackendError, build_backend
from .config import ModelConfig, RuntimeConfig
from .console import tolerate_unprintable
from .video import VideoError, find_tool

TIMED_FRAMES = 10


def _python() -> str:
    if not (3, 11) <= sys.version_info[:2] <= (3, 12):
        raise BackendError(f"Python 3.11 か 3.12 が要ります（今は {platform.python_version()}）")
    return platform.python_version()


def _ffmpeg() -> str:
    find_tool("ffprobe")
    done = subprocess.run([find_tool("ffmpeg"), "-hide_banner", "-encoders"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise VideoError("ffmpeg を実行できません")
    return "libx264 が使える" if "libx264" in done.stdout else "libx264 が無いので mpeg4 で書き出す（ブラウザで再生できないことがある）"


def _gpu() -> str:
    tool = shutil.which("nvidia-smi")
    if tool is None:
        raise BackendError("nvidia-smi がありません。NVIDIA のドライバーを入れてください")
    done = subprocess.run([tool, "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise BackendError(f"nvidia-smi が失敗しました: {(done.stdout + done.stderr).strip()[:200]}")
    return done.stdout.strip()


def _inference(device: str) -> str:
    backend = build_backend(ModelConfig(), RuntimeConfig(device=device))
    frame = np.full((1080, 1920, 3), 90, np.uint8)
    backend.infer(frame)  # 1回目は準備の時間が入るので測らない
    started = time.perf_counter()
    for _ in range(TIMED_FRAMES):
        backend.infer(frame)
    per_frame = (time.perf_counter() - started) / TIMED_FRAMES * 1000
    info = backend.describe()
    if device.startswith("cuda") and "CUDAExecutionProvider" not in info["providers"]:
        raise BackendError("GPU での推論に失敗し、CPU に切り替わりました。準備のスクリプトをもう一度実行し、直らなければドライバーを更新してください")
    return f"{info['providers'][0]}（ONNX Runtime {info['runtime_version']}）・人物検出 1コマ {per_frame:.0f} ミリ秒"


def run(device: str) -> bool:
    checks: list[tuple[str, Callable[[], str]]] = [("Python", _python), ("FFmpeg", _ffmpeg)]
    if device.startswith("cuda"):
        checks.append(("GPU", _gpu))
    checks.append(("推論", lambda: _inference(device)))
    ok = True
    for name, check in checks:
        try:
            print(f"[OK] {name}: {check()}", flush=True)
        except Exception as exc:  # 1つ失敗しても、残りの項目を確かめる
            ok = False
            print(f"[NG] {name}: {exc}", flush=True)
    return ok


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="check-env", description="解析を動かせるかを確かめる")
    p.add_argument("--device", default="cpu", help="cpu か cuda:0（既定: cpu）")
    ok = run(p.parse_args(argv).device)
    print("使えます" if ok else "NG の項目を直してください")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
