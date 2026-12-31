"""テスト用の合成動画。ffv1（可逆圧縮）で書くので、読み出した画素は書いた値と一致する。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Sequence

import numpy as np
import pytest

from cap_game_analysis.video import find_tool


def write_video(path: Path, frames: Sequence[np.ndarray], fps: float = 30.0) -> Path:
    height, width = frames[0].shape[:2]
    proc = subprocess.Popen(
        [find_tool("ffmpeg"), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}",
         "-r", str(fps), "-i", "-", "-c:v", "ffv1", "-pix_fmt", "bgr0", str(path)],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for frame in frames:
        proc.stdin.write(np.ascontiguousarray(frame, dtype=np.uint8).tobytes())
    proc.stdin.close()
    assert proc.wait() == 0
    return path


def write_turned(path: Path, frames: Sequence[np.ndarray], fps: float = 30.0) -> Path:
    """frames の向きで見える、スマホの縦撮りと同じ形の動画。画素は横倒しで、起こす向きの印だけが付く。"""
    lying = write_video(path.with_suffix(".lying.mkv"), [np.rot90(f, -1) for f in frames], fps)
    subprocess.run([find_tool("ffmpeg"), "-v", "error", "-y", "-display_rotation", "90", "-i", str(lying), "-c", "copy", str(path)], check=True)
    lying.unlink()
    return path


def stamped(index: int, width: int = 320, height: int = 240, base: int = 60) -> np.ndarray:
    """左上 8x8 に番号（下位8ビット）を書いた灰色の画像。"""
    frame = np.full((height, width, 3), base, np.uint8)
    frame[:8, :8] = index % 256
    return frame


@pytest.fixture
def video_factory(tmp_path):
    def make(frames: Sequence[np.ndarray], fps: float = 30.0, name: str = "clip.mkv") -> Path:
        return write_video(tmp_path / name, frames, fps)

    return make
