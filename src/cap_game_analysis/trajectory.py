"""画面上のキャップの位置から、軌道の形を推定する。

カメラが1台で奥行きが分からないため、リリースから marks.arrival_sec でベースに届くまで、一定の速さで進むとみなす。
球速が違えば誤差の出方も違うので、曲がりや落ちの大きさは測れない。形を見比べるためのもの。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np

from .camera import Camera
from .config import MarksConfig
from .course import HIP_FORWARD_M, Point

MIN_POINTS = 7
AFTER_SEC = 0.07
"""ベースを過ぎてから、この秒数までの点を使う"""
CURVE_HZ = 30


@dataclass(frozen=True)
class Spot:
    at_sec: float
    px: float
    py: float
    x: float
    z: float
    bounced: bool


def estimate(points: Mapping[int, Point], release: int, fps: float, camera: Camera, marks: MarksConfig,
             bounce: int | None) -> list[Spot]:
    start, spots = HIP_FORWARD_M - marks.distance_m, []
    for frame, (px, py) in sorted(points.items()):
        t = (frame - release) / fps
        if 0 <= t <= marks.arrival_sec + AFTER_SEC:
            x, _, z = camera.at_depth((px, py), start * (1 - t / marks.arrival_sec))
            spots.append(Spot(round(t, 4), px, py, float(x), float(z), bounce is not None and frame >= bounce))
    return spots


def fit(spots: Sequence[Spot]) -> list[tuple[float, float, float]] | None:
    """床に着く前の点に時間の2次式を当てはめ、（秒, 左右, 高さ）の並びにする。読んだ範囲の外へは延ばさない。"""
    flying = [s for s in spots if not s.bounced]
    if len(flying) < MIN_POINTS:
        return None
    t = np.array([s.at_sec for s in flying])
    x, z = (np.polyfit(t, [getattr(s, axis) for s in flying], 2) for axis in ("x", "z"))
    steps = np.arange(round(t[0] * CURVE_HZ), round(t[-1] * CURVE_HZ) + 1) / CURVE_HZ
    return [(round(float(s), 3), round(float(np.polyval(x, s)), 3), round(float(np.polyval(z, s)), 3)) for s in steps]
