"""COCO 17点から、3D推定モデルが受け取る Human3.6M 17点への変換。"""

from __future__ import annotations

import numpy as np

from ..backends import KEYPOINT_NAMES

_HIPS, _SHOULDERS = ("left_hip", "right_hip"), ("left_shoulder", "right_shoulder")

RECIPE: dict[str, tuple[str, ...]] = {
    "pelvis": _HIPS,
    "right_hip": ("right_hip",), "right_knee": ("right_knee",), "right_ankle": ("right_ankle",),
    "left_hip": ("left_hip",), "left_knee": ("left_knee",), "left_ankle": ("left_ankle",),
    "spine": _HIPS + _SHOULDERS,
    "neck": _SHOULDERS,
    "nose": ("nose",),
    "head": ("left_eye", "right_eye"),
    "left_shoulder": ("left_shoulder",), "left_elbow": ("left_elbow",), "left_wrist": ("left_wrist",),
    "right_shoulder": ("right_shoulder",), "right_elbow": ("right_elbow",), "right_wrist": ("right_wrist",),
}
"""H36M の点と、その元になる COCO の点。複数あれば平均する。

MotionBERT の coco2h36m と同じ対応。COCO に頭頂は無いので、head は両目の中点で代える。
"""

H36M_NAMES = tuple(RECIPE)


def to_h36m(points: np.ndarray, scores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(T, 17, 2) と (T, 17) を並べ替える。元の点が1つでも NaN なら NaN、信頼度は元の点の最小。"""
    parts = [[KEYPOINT_NAMES.index(n) for n in names] for names in RECIPE.values()]
    return (np.stack([points[:, p].mean(axis=1) for p in parts], axis=1),
            np.stack([scores[:, p].min(axis=1) for p in parts], axis=1))
