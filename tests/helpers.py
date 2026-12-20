"""骨格の合成データ。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from cap_game_analysis.backends import KEYPOINT_NAMES, Person

STANDING = {
    "nose": (100, 40), "left_eye": (96, 36), "right_eye": (104, 36), "left_ear": (92, 38), "right_ear": (108, 38),
    "left_shoulder": (85, 60), "right_shoulder": (115, 60), "left_elbow": (80, 85), "right_elbow": (120, 85),
    "left_wrist": (78, 110), "right_wrist": (122, 110), "left_hip": (90, 120), "right_hip": (110, 120),
    "left_knee": (90, 160), "right_knee": (110, 160), "left_ankle": (90, 200), "right_ankle": (110, 200),
}


def person(dx: float = 0, dy: float = 0, wrist: tuple[float, float] | None = None, score: float = 0.9,
           box: tuple[float, float, float, float] | None = None, ankle_lift: float = 0) -> Person:
    """立った姿勢。胴長 S は 60px。ankle_lift で左足首を上げる（px）。"""
    pts = np.array([STANDING[n] for n in KEYPOINT_NAMES], dtype=np.float64) + [dx, dy]
    if wrist is not None:
        pts[KEYPOINT_NAMES.index("right_wrist")] = wrist
    pts[KEYPOINT_NAMES.index("left_ankle"), 1] -= ankle_lift
    b = box or (70 + dx, 30 + dy, 130 + dx, 205 + dy)
    return Person(b, 0.95, pts, np.full(17, score))


def read_image(path: Path) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
