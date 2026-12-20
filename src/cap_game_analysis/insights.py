"""投手1人についての3つの問いに答える。

1. 球種の差は、リリースの何秒前から出るか
2. 同じ球種を、同じ形で投げられているか
3. 投げるうちに形が変わるか

カメラの位置は試合ごとに違うので、比べるのは同じ試合の球どうしだけにする。
たくさんの部位と時刻を見ると偶然でも差が出るため、ラベルを混ぜたときに出る最大の差を基準にする。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

SHUFFLES = 1000
LEVEL = 0.05
MIN_PER_TYPE = 5
MIN_FOR_TREND = 12
MIN_FOR_OUTLIER = 8
RUN = 6
"""この数だけ続けて差が出たときに、差があるとみなす（1つが 1/30 秒）。一瞬だけの差は拾わない"""
OUTLIER = 3.5


@dataclass(frozen=True)
class Divergence:
    start: dict[str, int | None]
    """系列 → 差が出始める位置（時刻の並びの中の番号）。出なければ None"""
    apart: dict[str, int | None]
    """系列 → 2つの球種の範囲が重ならなくなる位置"""
    level: float
    """偶然で出る差の上限。0.5 なら、球数が足りず何も言えない"""


def _first_run(mask: np.ndarray) -> int | None:
    for i in range(len(mask) - RUN + 1):
        if mask[i:i + RUN].all():
            return i
    return None


def _shuffle(values: np.ndarray, strata: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    out = values.copy()
    for s in np.unique(strata):
        at = np.flatnonzero(strata == s)
        out[at] = values[rng.permutation(at)]
    return out


def divergence(series: dict[str, np.ndarray], is_second: np.ndarray, games: np.ndarray, seed: int = 0) -> Divergence | None:
    """series は 系列 → (球, 時刻)。球が足りなければ None。"""
    if min(is_second.sum(), (~is_second).sum()) < MIN_PER_TYPE:
        return None
    names = list(series)
    x = np.concatenate([series[n] for n in names], axis=1)
    same = (games[:, None] == games[None, :])[:, :, None]
    seen = ~np.isnan(x)
    usable = (seen[:, None] & seen[None, :] & same).astype(np.float32)
    # 同じ試合の2球で、どちらの値が大きいか。+1 か -1 で、同じなら 0
    wins = np.sign(np.nan_to_num(x)[:, None] - np.nan_to_num(x)[None, :]).astype(np.float32) * usable

    def gap(labels: np.ndarray) -> np.ndarray:
        """片方が必ず大きいと ±0.5、差が無いと 0。見えた組が半分に満たない時刻は NaN。"""
        a, b = labels, ~labels
        pairs = usable[np.ix_(a, b)].sum((0, 1))
        possible = int(same[np.ix_(a, b)].sum())
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where(pairs * 2 >= max(possible, 1), wins[np.ix_(a, b)].sum((0, 1)) / pairs / 2, np.nan)

    if not same[np.ix_(is_second, ~is_second)].any():
        return None
    rng = np.random.default_rng(seed)
    largest = [np.nanmax(np.abs(np.append(gap(_shuffle(is_second, games, rng)), 0.0))) for _ in range(SHUFFLES)]
    level = float(np.quantile(largest, 1 - LEVEL))
    start, apart = {}, {}
    for name, g in zip(names, np.split(gap(is_second), len(names))):
        g = np.nan_to_num(g)
        runs = [i for sign in (1, -1) if (i := _first_run(sign * g > level + 1e-6)) is not None]
        full = [i for sign in (1, -1) if (i := _first_run(sign * g > 0.5 - 1e-6)) is not None]
        start[name], apart[name] = min(runs, default=None), min(full, default=None) if runs else None
    return Divergence(start, apart, level)


def spread(values: np.ndarray, games: np.ndarray) -> float | None:
    """試合ごとの平均からのばらつき（標準偏差）。"""
    ok = ~np.isnan(values)
    v, g = values[ok], games[ok]
    free = len(v) - len(np.unique(g))
    if free < MIN_PER_TYPE - 1:
        return None
    return float(np.sqrt(sum(((v[g == s] - v[g == s].mean()) ** 2).sum() for s in np.unique(g)) / free))


def outliers(values: np.ndarray, games: np.ndarray) -> list[int]:
    """同じ試合・同じ球種の中で、中央値から大きく外れた球の位置。"""
    found = []
    for s in np.unique(games):
        at = np.flatnonzero((games == s) & ~np.isnan(values))
        if len(at) < MIN_FOR_OUTLIER:
            continue
        away = np.abs(values[at] - np.median(values[at]))
        scale = 1.4826 * np.median(away)
        if scale > 0:
            found += [int(i) for i in at[away / scale > OUTLIER]]
    return sorted(found)


@dataclass(frozen=True)
class Trend:
    metric: str
    change: float
    """前半と後半の中央値の差（試合と球種の違いは除いてある）"""
    p: float
    """全部の数値を見たことを織り込んだ、偶然でも出る確率"""


def _ranks(values: np.ndarray) -> np.ndarray:
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    return (np.cumsum(counts) - (counts - 1) / 2)[inverse]


def _correlation(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a - a.mean(), b - b.mean()
    size = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return 0.0 if size == 0 else float((a * b).sum() / size)


def trends(metrics: dict[str, np.ndarray], order: np.ndarray, strata: np.ndarray, seed: int = 0) -> list[Trend] | None:
    """投げた順との関係。strata（試合と球種の組）の中だけで比べる。球が足りなければ None。"""
    prepared = {}
    for name, values in metrics.items():
        ok = ~np.isnan(values)
        for s in np.unique(strata):
            if (ok & (strata == s)).sum() < 2:
                ok &= strata != s
        if ok.sum() < MIN_FOR_TREND:
            continue
        rest, place, group = values[ok].copy(), order[ok].astype(float), strata[ok]
        ranks = np.empty(len(rest))
        for s in np.unique(group):
            at = group == s
            rest[at] -= np.median(rest[at])
            # 組ごとに順位を 0 中心の -0.5〜0.5 にそろえる
            ranks[at] = (_ranks(rest[at]) - (at.sum() + 1) / 2) / at.sum()
            place[at] = (_ranks(place[at]) - (at.sum() + 1) / 2) / at.sum()
        prepared[name] = (np.flatnonzero(ok), rest, ranks, place)
    if not prepared:
        return None
    rng, largest = np.random.default_rng(seed), []
    for _ in range(SHUFFLES):
        # 同じ並べ替えを全部の数値に当て、数値どうしの関係を保つ
        mixed = _shuffle(np.arange(len(order)), strata, rng)
        best = 0.0
        for at, _, ranks, place in prepared.values():
            lookup = np.full(len(order), np.nan)
            lookup[at] = place
            moved = lookup[mixed[at]]
            seen = ~np.isnan(moved)
            best = max(best, abs(_correlation(ranks[seen], moved[seen])))
        largest.append(best)
    out = []
    for name, (_, rest, ranks, place) in prepared.items():
        size = abs(_correlation(ranks, place))
        p = (1 + sum(v >= size - 1e-9 for v in largest)) / (SHUFFLES + 1)
        late = place > 0
        out.append(Trend(name, float(np.median(rest[late]) - np.median(rest[~late])), float(p)))
    return sorted(out, key=lambda t: t.p)
