"""1球ごとの動画の書き出しと、確認用の画像への骨格の描き込み。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

from .backends import KEYPOINT_NAMES, Person
from .video import find_tool

# BGR。投手は橙、打者は水色
ROLE_COLORS = {"pitcher": (0, 140, 255), "batter": (255, 200, 0)}
OTHER_COLOR = (160, 160, 160)
MIN_SCORE = 0.3

EDGES = (
    ("left_shoulder", "right_shoulder"), ("left_hip", "right_hip"),
    ("left_shoulder", "left_hip"), ("right_shoulder", "right_hip"),
    ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
    ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"),
    ("left_hip", "left_knee"), ("left_knee", "left_ankle"),
    ("right_hip", "right_knee"), ("right_knee", "right_ankle"),
    ("nose", "left_eye"), ("nose", "right_eye"), ("left_eye", "left_ear"), ("right_eye", "right_ear"),
)
_INDEX = {n: i for i, n in enumerate(KEYPOINT_NAMES)}


def draw_person(image: np.ndarray, person: Person, color: tuple[int, int, int], label: str | None) -> None:
    pts = person.keypoints
    ok = (person.scores >= MIN_SCORE) & ~np.isnan(pts).any(axis=1)
    for a, b in EDGES:
        i, j = _INDEX[a], _INDEX[b]
        if ok[i] and ok[j]:
            cv2.line(image, tuple(int(v) for v in pts[i]), tuple(int(v) for v in pts[j]), color, 2, cv2.LINE_AA)
    for k in np.flatnonzero(ok):
        cv2.circle(image, tuple(int(v) for v in pts[k]), 3, color, -1, cv2.LINE_AA)
    x1, y1, x2, y2 = (int(v) for v in person.box)
    cv2.rectangle(image, (x1, y1), (x2, y2), color, 1)
    if label:
        cv2.putText(image, label, (x1, max(12, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)


def draw_header(image: np.ndarray, lines: list[str]) -> None:
    for row, text in enumerate(lines):
        y = 22 + row * 20
        cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)


class VideoSink:
    """生の BGR フレームを ffmpeg に流して MP4（H.264、ブラウザで再生できる形式）にする。"""

    def __init__(self, path: Path, width: int, height: int, fps: float, threads: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        encoder = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"] if _has_x264() else ["-c:v", "mpeg4", "-q:v", "4"]
        self._proc = subprocess.Popen(
            [find_tool("ffmpeg"), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
             "-s", f"{width}x{height}", "-r", f"{fps:.6f}", "-i", "-", "-threads", str(threads),
             *encoder, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)],
            stdin=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    def write(self, frame: np.ndarray) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.write(np.ascontiguousarray(frame).tobytes())

    def close(self) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.close()
        err = self._proc.stderr.read().decode(errors="replace") if self._proc.stderr else ""
        if self._proc.wait() != 0:
            raise RuntimeError(f"ffmpeg で動画を書き出せませんでした: {err[:300]}")


_X264: bool | None = None


def _has_x264() -> bool:
    global _X264
    if _X264 is None:
        out = subprocess.run([find_tool("ffmpeg"), "-hide_banner", "-encoders"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        _X264 = "libx264" in out.stdout
    return _X264
