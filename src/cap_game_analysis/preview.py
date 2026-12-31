"""設定した範囲（ROI）を動画のフレームに重ねた画像を作る。範囲を決めるときに使う。

動画の 20%・40%・60%・80% の時刻のフレームに、0.1 刻みの目盛りと3つの範囲を描き、2x2 に並べる。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

from .config import GameConfig, Rect
from .video import VideoError, VideoInfo, find_tool, write_jpeg

# BGR。動きを見る範囲は緑、投手は橙、打者は水色（画面で重ねる骨格と同じ色）
COLORS = {"activity_roi": (0, 200, 0), "pitcher_roi": (0, 140, 255), "batter_roi": (255, 200, 0)}


def snapshot(info: VideoInfo, seconds: float) -> np.ndarray:
    """指定した時刻付近のフレームを1枚取る（確認用なので、時刻は厳密でなくてよい）。"""
    out = subprocess.run(
        [find_tool("ffmpeg"), "-v", "error", "-ss", f"{seconds:.3f}", "-i", info.path, "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        capture_output=True, check=False,
    )
    size = info.width * info.height * 3
    if len(out.stdout) < size:
        raise VideoError(f"{seconds:.1f} 秒のフレームを取り出せません")
    return np.frombuffer(out.stdout[:size], np.uint8).reshape(info.height, info.width, 3).copy()


def draw_grid(image: np.ndarray) -> None:
    height, width = image.shape[:2]
    for k in range(1, 10):
        x, y = width * k // 10, height * k // 10
        cv2.line(image, (x, 0), (x, height), (255, 255, 255), 1)
        cv2.line(image, (0, y), (width, y), (255, 255, 255), 1)
        cv2.putText(image, f"{k / 10:.1f}", (x + 3, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.putText(image, f"{k / 10:.1f}", (3, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)


def draw_rect(image: np.ndarray, rect: Rect | None, name: str) -> None:
    if rect is None:
        return
    height, width = image.shape[:2]
    x, y, w, h = rect
    p1, p2 = (int(x * width), int(y * height)), (int((x + w) * width) - 1, int((y + h) * height) - 1)
    cv2.rectangle(image, p1, p2, COLORS[name], 3)
    cv2.putText(image, name, (p1[0] + 4, p1[1] + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7, COLORS[name], 2)


def write_preview(info: VideoInfo, config: GameConfig, path: Path) -> Path:
    duration = info.timestamps[-1] if info.timestamps else info.frame_count / info.fps
    tiles = []
    for ratio in (0.2, 0.4, 0.6, 0.8):
        image = snapshot(info, duration * ratio)
        draw_grid(image)
        draw_rect(image, config.activity_roi, "activity_roi")
        draw_rect(image, config.roles.pitcher_roi, "pitcher_roi")
        draw_rect(image, config.roles.batter_roi, "batter_roi")
        cv2.putText(image, f"t={duration * ratio:.0f}s", (10, info.height - 12), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                    (0, 0, 255), 2)
        scale = 960 / max(info.width, info.height)
        tiles.append(cv2.resize(image, (round(info.width * scale), round(info.height * scale))))
    grid = np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])
    path.parent.mkdir(parents=True, exist_ok=True)
    write_jpeg(path, grid, 85)
    return path
