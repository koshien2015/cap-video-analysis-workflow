"""保存済みの2D骨格を、2D→3D の推定モデルへの入力にそろえる。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..backends import KEYPOINT_NAMES
from ..posetrack import PoseTrack
from .skeleton import H36M_NAMES, to_h36m

PREPARE_VERSION = "prepare/0.1"
MIN_SCORE = 0.3
MAX_GAP_SEC = 0.1
"""これより長く見えない点は、入力だけ埋めて、出力では推定不能とする。"""

OBSERVED, INTERPOLATED, MISSING = "observed", "interpolated", "missing"
OPTIONAL = ("head",)
"""投手の後ろからは目が見えないことがあるので、無くても推定する点。"""


class LiftError(ValueError):
    pass


@dataclass(frozen=True)
class LiftInput:
    frames: np.ndarray
    """元の動画でのコマ番号"""
    times: np.ndarray
    model_input: np.ndarray
    """(T, 17, 3)。x, y は切り抜きの中心を0、端を±1とした値。3つ目は信頼度"""
    observed_confidence: np.ndarray
    """(T, 17)。見えなかった点は NaN"""
    state: tuple[tuple[str, ...], ...]
    crop: tuple[float, float, float]
    """正方形の左上の x, y と一辺（元の画素）"""

    def to_pixels(self, xy: np.ndarray) -> np.ndarray:
        x, y, side = self.crop
        return (np.asarray(xy, dtype=np.float64) + 1) / 2 * side + [x, y]


def _coco(track: PoseTrack) -> tuple[np.ndarray, np.ndarray]:
    points = np.full((len(track.samples), len(KEYPOINT_NAMES), 2), np.nan)
    scores = np.zeros(points.shape[:2])
    for i, s in enumerate(track.samples):
        if s.person is not None:
            points[i], scores[i] = s.person.keypoints, np.clip(s.person.scores, 0, 1)
    scores[np.isnan(points).any(axis=2)] = 0
    points[scores < MIN_SCORE] = np.nan
    return points, scores


def _states(seen: np.ndarray, max_gap: int) -> np.ndarray:
    """1点ぶんの (T,)。両側が見えていて短い欠損だけを補ったことにする。"""
    state = np.where(seen, OBSERVED, MISSING).astype(object)
    known = np.flatnonzero(seen)
    for a, b in zip(known, known[1:]):
        if 0 < b - a - 1 <= max_gap:
            state[a + 1:b] = INTERPOLATED
    return state


def prepare(track: PoseTrack, fps: float, screen: tuple[int, int] | None = None) -> LiftInput:
    """screen に画面の幅と高さを渡すと、人物の範囲でなく画面の幅で正規化する。"""
    frames = np.array([s.frame_index for s in track.samples], dtype=int)
    if not len(frames) or (np.diff(frames) != 1).any():
        raise LiftError("骨格のコマが連続していません")
    points, scores = to_h36m(*_coco(track))
    seen = ~np.isnan(points).any(axis=2)
    if lost := [n for n, ok in zip(H36M_NAMES, seen.any(axis=0)) if not ok and n not in OPTIONAL]:
        raise LiftError(f"一度も見えない関節があります: {', '.join(lost)}")

    steps = np.arange(len(frames))
    max_gap = int(MAX_GAP_SEC * fps + 1e-6)
    filled, confidence, state = points.copy(), scores.copy(), np.empty(seen.shape, dtype=object)
    for j in range(len(H36M_NAMES)):
        ok = seen[:, j]
        state[:, j] = _states(ok, max_gap)
        if ok.any():
            for axis in range(2):
                filled[:, j, axis] = np.interp(steps, steps[ok], points[ok, j, axis])
            confidence[:, j] = np.interp(steps, steps[ok], scores[ok, j])
        confidence[state[:, j] == MISSING, j] = 0
    for name in OPTIONAL:
        if not seen[:, H36M_NAMES.index(name)].any():
            filled[:, H36M_NAMES.index(name)] = filled[:, H36M_NAMES.index("nose")]

    low, high = np.nanmin(points, axis=(0, 1)), np.nanmax(points, axis=(0, 1))
    side = float((high - low).max())
    x, y = (float(v) for v in (low + high - side) / 2)
    if screen is not None:
        x, y, side = 0.0, (screen[1] - screen[0]) / 2, float(screen[0])
    xy = np.clip((filled - [x, y]) / side * 2 - 1, -1, 1)
    return LiftInput(
        frames, np.array([s.timestamp for s in track.samples]),
        np.concatenate([xy, confidence[..., None]], axis=2).astype(np.float32),
        np.where(seen, scores, np.nan), tuple(map(tuple, state)), (x, y, side),
    )
