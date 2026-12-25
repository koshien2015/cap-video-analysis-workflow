"""フォームの数値と、ボールになったかどうかの関係を判定する。

カメラの位置は試合で、姿勢は球種で違うので、比べるのは同じ組（同じ試合の同じ球種）の球どうしに限る。
"""

from __future__ import annotations

from typing import Mapping

import numpy as np

from .course import correlation, relate
from .insights import LEVEL

MIN_KNOWN, MIN_EACH = 20, 5


def thirds(values: np.ndarray, ball: np.ndarray, strata: np.ndarray) -> list[list[int]]:
    """組ごとに値の小さい順で3つに分け、[ボールの球数, 球数] を数える。"""
    counts, known = [[0, 0] for _ in range(3)], ~np.isnan(values) & ~np.isnan(ball)
    for s in np.unique(strata[known]):
        at = np.flatnonzero(known & (strata == s))
        for i, k in enumerate(at[np.argsort(values[at], kind="stable")]):
            part = counts[i * 3 // len(at)]
            part[0] += int(ball[k])
            part[1] += 1
    return counts


def spread(values: np.ndarray, strata: np.ndarray) -> float | None:
    """組の平均からのばらつき（標準偏差）。2球以上ある組だけを使う。"""
    apart = [own - own.mean() for s in np.unique(strata) if len(own := values[(strata == s) & ~np.isnan(values)]) > 1]
    return float(np.std(np.concatenate(apart))) if apart else None


def relate_ball(metrics: Mapping[str, np.ndarray], ball: np.ndarray, strata: np.ndarray, games: np.ndarray,
                errors: Mapping[str, float | None]) -> list[dict]:
    """ball は 1（ボール・死球）、0（それ以外）、nan（分からない）。

    verdict は related（関係がありそう）、unclear（はっきりしない）、few（球数が足りない）。
    """
    known = ~np.isnan(ball)
    found = {r.metric: r for r in relate({k: v[known] for k, v in metrics.items()}, {"ball": ball[known]}, strata[known])} \
        if known.any() else {}
    result = []
    for name, values in metrics.items():
        used = known & ~np.isnan(values)
        balls, count = int(ball[used].sum()), int(used.sum())
        r, error, size = found.get(name), errors.get(name), spread(np.where(known, values, np.nan), strata)
        if count < MIN_KNOWN or min(balls, count - balls) < MIN_EACH or r is None:
            verdict = "few"
        else:
            steady = error is not None and size is not None and error < size
            verdict = "related" if r.p < LEVEL and steady else "unclear"
        by_game = {str(g): [round(correlation(values[at], ball[at], strata[at]), 3), int(at.sum())]
                   for g in np.unique(games[used]) if (at := used & (games == g)).any()}
        result.append({"metric": name, "verdict": verdict, "count": count, "balls": balls, "r": r and r.r, "p": r and round(r.p, 4),
                       "thirds": thirds(values, ball, strata), "games": by_game,
                       "spread": size, "error": error})
    return result
