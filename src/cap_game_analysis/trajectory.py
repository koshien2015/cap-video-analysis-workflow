"""画面上のキャップの位置から、軌道の形を推定する。

カメラが1台で奥行きが分からないため、進み方を仮定して奥行きを決める。仮定は2通りある。

- estimate と fit: どの球も marks.arrival_sec でベースに届くまで、一定の速さで進む。コースと同じ仮定で、正面の図に使う。
- fly: 空気抵抗で徐々に減速する。捕球のコマが分かる球は、球ごとの速さを使う。3D の図に使う。

どちらも、曲がりや落ちの大きさは測れない。形を見比べるためのもの。
"""

from __future__ import annotations

import math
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
END_SPEED = 0.7
"""ベースに届くときの速さの、リリースのときに対する割合。BSG-2 で初速と終速を測った試合の球のうち、リリースからベースまで
（8.22m）に近い 8m を追えた42球（7試合）の中央値。球による幅は大きく、半分の球が 0.56〜0.73 に入る。
marks に入れると、値を変えたときにキャップの軌道の求め直しになるので、ここに置く"""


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


def _steps(first: float, last: float) -> np.ndarray:
    return np.arange(round(first * CURVE_HZ), round(last * CURVE_HZ) + 1) / CURVE_HZ


def fit(spots: Sequence[Spot]) -> list[tuple[float, float, float]] | None:
    """床に着く前の点に時間の2次式を当てはめ、（秒, 左右, 高さ）の並びにする。読んだ範囲の外へは延ばさない。"""
    flying = [s for s in spots if not s.bounced]
    if len(flying) < MIN_POINTS:
        return None
    t = np.array([s.at_sec for s in flying])
    x, z = (np.polyfit(t, [getattr(s, axis) for s in flying], 2) for axis in ("x", "z"))
    steps = _steps(t[0], t[-1])
    return [(round(float(s), 3), round(float(np.polyval(x, s)), 3), round(float(np.polyval(z, s)), 3)) for s in steps]


@dataclass(frozen=True)
class Pace:
    """速さの2乗に比例する抵抗で減速する球の、進み方。減り方は、飛んだ距離だけで決まる。"""

    start: float
    """リリースの奥行き（m）。ベースの前の辺が 0"""
    speed: float
    """初速（m/s）"""
    drag: float
    """1m 進むごとに速さが減る割合"""

    def depth(self, t: float) -> float:
        return self.start + math.log1p(self.drag * self.speed * t) / self.drag

    @property
    def arrival(self) -> float:
        """ベースに届く時刻（リリースからの秒）"""
        return math.expm1(-self.drag * self.start) / (self.drag * self.speed)


def pace_of(marks: MarksConfig, caught_sec: float | None) -> Pace:
    """caught_sec はリリースから捕球まで。平均球速と同じく、そのとき投捕間の長さをちょうど飛んだとみなす。"""
    start = HIP_FORWARD_M - marks.distance_m
    drag = math.log(END_SPEED) / start
    length, sec = (-start, marks.arrival_sec) if caught_sec is None else (marks.distance_m, caught_sec)
    return Pace(start, math.expm1(drag * length) / (drag * sec), drag)


@dataclass(frozen=True)
class Flight3D:
    path: list[tuple[float, float, float, float]]
    """（秒, 左右, 奥行き, 高さ）。奥行きはベースの前の辺が 0 で、投手側がマイナス"""
    arrival: float
    """ベースに届く時刻（リリースからの秒）"""
    timed: bool
    """捕球のコマから、球ごとの速さを決めたか。False なら marks.arrival_sec で届くとみなした目安"""
    release: tuple[float, float, float] | None
    """リリースのときの投げる手（左右, 奥行き, 高さ）。手が見えなければ None。軌道はここから始まるが、間は見えていない"""


def fly(points: Mapping[int, Point], release: int, fps: float, camera: Camera, marks: MarksConfig,
        caught_sec: float | None, bounce: int | None, hand: Point | None = None) -> Flight3D | None:
    """床に着く前の、ベースまでの軌道。見えた範囲の外へは延ばさない。hand は、リリースのときの投げる手の画面上の位置。"""
    pace = pace_of(marks, caught_sec)
    seen = sorted(((frame - release) / fps, at) for frame, at in points.items() if bounce is None or frame < bounce)
    seen = [(t, at) for t, at in seen if 0 <= t <= pace.arrival + AFTER_SEC]
    if len(seen) < MIN_POINTS:
        return None
    times = np.array([t for t, _ in seen])
    places = np.array([camera.at_depth(at, pace.depth(t)) for t, at in seen])
    x, z = (np.polyfit(times, places[:, axis], 2) for axis in (0, 2))
    steps = [float(t) for t in _steps(times[0], times[-1]) if t < pace.arrival]
    if times[-1] >= pace.arrival:
        steps.append(pace.arrival)
    path = [tuple(round(float(v), 3) for v in (t, np.polyval(x, t), pace.depth(t), np.polyval(z, t))) for t in steps]
    start = None if hand is None else tuple(round(float(v), 3) for v in camera.at_depth(hand, pace.start))
    return Flight3D(path, round(pace.arrival, 3), caught_sec is not None, start)
