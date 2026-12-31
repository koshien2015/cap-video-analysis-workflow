"""投手板とホームベースの画面上の位置から、固定カメラの位置と向きを求める。

座標はメートルで、ホームベースの前の辺の中央を原点とし、投手から見て右を x、投手から離れる向きを y、上を z とする。
投手板は y = -(投捕間) にある。1台のカメラでは奥行きが分からないので、画面上の点は、奥行きか高さを決めて初めて位置になる。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np

from .config import ConfigError, MarksConfig

RUBBER_M, PLATE_M = 0.61, 0.432
"""投手板と、ホームベースの前の辺の長さ"""
MAX_ERROR = 0.01
"""当てはめのずれの上限（画面の長い辺に対する比）。これを超えたら、位置の書き間違いとみなす"""
STEPS = 200


def _rotation(yaw: float, pitch: float, roll: float) -> np.ndarray:
    """行が、カメラの右、下、前の向き。"""
    front = np.array([np.sin(yaw) * np.cos(pitch), np.cos(yaw) * np.cos(pitch), -np.sin(pitch)])
    right = np.array([np.cos(yaw), -np.sin(yaw), 0.0])
    # np.cross(front, right) と同じ。何万回も呼ぶので、直に書く
    down = np.array([front[1] * right[2] - front[2] * right[1], front[2] * right[0] - front[0] * right[2],
                     front[0] * right[1] - front[1] * right[0]])
    return np.array([np.cos(roll) * right + np.sin(roll) * down, -np.sin(roll) * right + np.cos(roll) * down, front])


@dataclass(frozen=True)
class Camera:
    focal: float
    position: tuple[float, float, float]
    angles: tuple[float, float, float]
    """左右の向き、下向き、傾き（ラジアン）"""
    size: tuple[int, int]
    error: float = 0.0
    """投手板とベースの4点の、当てはめのずれの最大（px）"""

    @cached_property
    def _turn(self) -> np.ndarray:
        return _rotation(*self.angles)

    def project(self, points: np.ndarray) -> np.ndarray:
        seen = (np.atleast_2d(points) - self.position) @ self._turn.T
        return seen[:, :2] / seen[:, 2:] * self.focal + np.array(self.size) / 2

    def _cut(self, pixel, axis: int, value: float) -> np.ndarray:
        ray = np.array([(pixel[0] - self.size[0] / 2) / self.focal, (pixel[1] - self.size[1] / 2) / self.focal, 1.0])
        ray = ray @ self._turn
        return np.array(self.position) + ray * (value - self.position[axis]) / ray[axis]

    def at_depth(self, pixel, y: float) -> np.ndarray:
        """奥行き y の面にあるとしたときの位置。"""
        return self._cut(pixel, 1, y)

    def at_height(self, pixel, z: float) -> np.ndarray:
        """床から高さ z にあるとしたときの位置。"""
        return self._cut(pixel, 2, z)


def _fit(start: np.ndarray, world: np.ndarray, image: np.ndarray, size: tuple[int, int]) -> tuple[float, np.ndarray]:
    """Levenberg-Marquardt。三脚で撮るので、傾き（最後の値）は小さいとみなす。"""
    units = np.array([1000, 1, 1, 1, 0.1, 0.1, 0.1])

    def residual(p: np.ndarray) -> np.ndarray:
        return np.append((Camera(p[0], tuple(p[1:4]), tuple(p[4:]), size).project(world) - image).ravel(), p[6] * max(size) / 6)

    p, damping = start, 1e-3
    r = residual(p)
    for _ in range(STEPS):
        jacobian = np.stack([(residual(p + units * 1e-5 * e) - r) / 1e-5 for e in np.eye(7)], axis=1)
        normal = jacobian.T @ jacobian
        moved = p - units * np.linalg.solve(normal + damping * np.trace(normal) / 7 * np.eye(7), jacobian.T @ r)
        tried = residual(moved)
        if moved[0] > 0 and np.isfinite(tried).all() and tried @ tried < r @ r:
            p, r, damping = moved, tried, damping / 3
        elif damping > 1e8:
            break
        else:
            damping *= 4
    return float(r @ r), p


def solve_camera(marks: MarksConfig, size: tuple[int, int]) -> Camera:
    image = np.array([*marks.rubber, *marks.plate]) * size
    d, long_edge = marks.distance_m, max(size)  # 縦に構えても、同じレンズなら焦点距離の画素数は変わらない
    world = np.array([(-RUBBER_M / 2, -d, 0), (RUBBER_M / 2, -d, 0), (-PLATE_M / 2, 0, 0), (PLATE_M / 2, 0, 0)])
    starts = [np.array([long_edge * f, x, -d - back, 1.6, 0.0, 0.05, 0.0]) for f in (0.8, 1.3, 2.1) for back in (3, 6) for x in (-1.5, 0, 1.5)]
    _, p = min((_fit(s, world, image, size) for s in starts), key=lambda r: r[0])
    camera = Camera(float(p[0]), tuple(map(float, p[1:4])), tuple(map(float, p[4:])), size)
    error = float(np.abs(camera.project(world) - image).max())
    if error > MAX_ERROR * long_edge or camera.position[2] <= 0 or camera.position[1] >= -d:
        raise ConfigError(f"marks の投手板とホームベースの位置から、カメラの位置が決まりません（ずれ {error:.0f}px）")
    return Camera(camera.focal, camera.position, camera.angles, size, error)
