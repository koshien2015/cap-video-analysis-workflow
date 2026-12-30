"""速い動きを均されにくくする時間の引き伸ばしと、モデルの上限より長い入力の窓分け。"""

from __future__ import annotations

from typing import Protocol

import numpy as np

from .lifting import LiftError


class Lifter(Protocol):
    max_frames: int

    def infer(self, model_input: np.ndarray) -> np.ndarray: ...


def _stretch(x: np.ndarray, times: int) -> np.ndarray:
    """コマの間を直線で埋める。元のコマは times コマごとに残る。"""
    if times == 1:
        return x
    at = np.arange((len(x) - 1) * times + 1) / times
    low = np.minimum(at.astype(int), len(x) - 2)
    part = (at - low)[:, None, None]
    return x[low] * (1 - part) + x[low + 1] * part


def infer_long(lifter: Lifter, model_input: np.ndarray, stretch: int = 1) -> np.ndarray:
    """元のコマの分だけを返す。窓は半分ずつ重ね、重なりを直線の重みで混ぜる。"""
    if not isinstance(stretch, int) or stretch < 1:
        raise LiftError(f"引き伸ばしは1以上の整数で指定してください: {stretch}")
    if len(model_input) < 2:
        stretch = 1
    x, size = _stretch(model_input, stretch), lifter.max_frames
    out = np.asarray(lifter.infer(x[:size]), dtype=np.float64)
    while len(out) < len(x):
        start = min(len(out) - size // 2, len(x) - size)
        new = np.array(lifter.infer(x[start:start + size]), dtype=np.float64)
        shared = len(out) - start
        # 奥行きの0は窓ごとに違うので、重なりの骨盤でそろえる
        new[..., 2] += (out[start:, 0, 2] - new[:shared, 0, 2]).mean()
        weight = (np.arange(1, shared + 1) / (shared + 1))[:, None, None]
        out = np.concatenate([out[:start], out[start:] * (1 - weight) + new[:shared] * weight, new[shared:]])
    return out[::stretch]
