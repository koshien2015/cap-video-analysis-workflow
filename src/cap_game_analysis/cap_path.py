"""1球の中の検出から、キャップの軌道に乗るものだけを選ぶ。

モデルの信頼度は体育館によって高さが変わるので、信頼度だけで切ると正しい検出も捨てる。
代わりに、コマごとに最も確かな候補を低い信頼度でも残し、滑らかな曲線（時間の2次式）に乗るかで選ぶ。
"""

from __future__ import annotations

from itertools import combinations
from typing import Sequence

import numpy as np

TOLERANCE_PX = 6.0
MIN_SCORE = 0.02
MIN_POINTS = 5
MIN_SHARE = 0.7
"""軌道に乗る検出が、最初から最後のコマまでのうち占める割合の下限。
下回る球は、コースが6pxを超えてずれることが多かった（6試合で、間違い9球のうち7球が下回り、正しい97球では4球だけ）"""
MIN_TRAVEL_PX = 12.0
"""これより動かない列は、止まった物とみなす"""

Found = tuple[float, float, float, float]
"""時刻（コマ）, x, y, 信頼度"""


def _solve(times: np.ndarray, points: np.ndarray, degree: int = 2) -> np.ndarray:
    return np.linalg.lstsq(np.vander(times, degree + 1), points, rcond=None)[0]


def fit_path(found: Sequence[Found]) -> dict[float, tuple[float, float]]:
    """時刻 → 位置。軌道に乗った検出はその位置、間の抜けたコマは曲線上の位置を返す。軌道が無ければ空。"""
    kept = np.array(sorted(f for f in found if f[3] >= MIN_SCORE), dtype=float).reshape(-1, 4)
    if len(kept) < MIN_POINTS:
        return {}
    times, points, scores = kept[:, 0] - kept[0, 0], kept[:, 1:3], np.sqrt(kept[:, 3])
    basis = np.vander(times, 3)
    best, inside = 0.0, None
    # 1球は十数コマなので、すべての3点の組を試せる。結果が毎回同じになる
    for trio in combinations(range(len(kept)), 3):
        index = list(trio)
        curve = np.linalg.solve(basis[index], points[index])
        near = np.linalg.norm(basis @ curve - points, axis=1) <= TOLERANCE_PX
        if near.sum() >= MIN_POINTS and (total := float(scores[near].sum())) > best:
            best, inside = total, near
    if inside is None:
        return {}
    curve = _solve(times[inside], points[inside])
    first, last = np.flatnonzero(inside)[[0, -1]]
    everything = sorted({f[0] for f in found if kept[first, 0] <= f[0] <= kept[last, 0]})
    travel = float(np.linalg.norm(points[first] - points[last]))
    if inside.sum() < MIN_SHARE * len(everything) or travel < MIN_TRAVEL_PX:
        return {}
    chosen = {t: (float(x), float(y)) for t, (x, y) in zip(kept[inside, 0], points[inside])}
    for t in everything:
        if t not in chosen:
            x, y = np.vander([t - kept[0, 0]], 3)[0] @ curve
            chosen[t] = (float(x), float(y))
    return dict(sorted(chosen.items()))
