import numpy as np

from cap_game_analysis.insights import divergence, outliers, spread, trends

RNG = np.random.default_rng(1)


def _series(n=20, steps=31, start=15, size=5.0):
    second = np.arange(n) % 2 == 1
    x = RNG.normal(size=(n, steps))
    x[second, start:] += size
    return x, second


def test_差が出始める位置を見つける():
    x, second = _series()
    d = divergence({"a": x, "b": RNG.normal(size=x.shape)}, second, np.zeros(20))
    assert 13 <= d.start["a"] <= 16
    assert d.start["b"] is None and d.apart["b"] is None
    assert d.apart["a"] >= d.start["a"]


def test_差が無いときに見つけてしまう割合は低い():
    found = 0
    for seed in range(20):
        x = np.random.default_rng(seed).normal(size=(20, 31))
        found += divergence({"a": x}, np.arange(20) % 2 == 1, np.zeros(20), seed).start["a"] is not None
    assert found <= 2


def test_試合ごとの撮り方の違いを球種の差と間違えない():
    # 試合1はほとんど球種A、試合2はほとんど球種B。値は試合だけで決まる
    games = np.repeat([0, 1], 12)
    second = np.array([0] * 9 + [1] * 3 + [0] * 3 + [1] * 9, dtype=bool)
    x = RNG.normal(size=(24, 31)) + games[:, None] * 50
    assert divergence({"a": x}, second, games).start["a"] is None


def test_球が足りなければ答えない():
    x, second = _series(n=8)
    assert divergence({"a": x}, second, np.zeros(8)) is None
    assert divergence({"a": np.zeros((20, 31))}, np.arange(20) >= 10, (np.arange(20) >= 10).astype(int)) is None


def test_ばらつきは試合ごとの平均から測る():
    values = np.tile([0.0, 2.0], 10) + np.repeat([0, 100], 10)
    assert spread(values, np.repeat([0, 1], 10)) < 1.2
    assert spread(np.array([1.0, 2.0, np.nan]), np.zeros(3)) is None


def test_大きく外れた球だけを挙げる():
    values = np.append(np.linspace(0.9, 1.1, 10), [3.0, np.nan])
    assert outliers(values, np.zeros(12)) == [10]


def test_投げた順の変化は球種の並びと分けて見る():
    order, kind = np.arange(24), np.repeat([0, 1], 12)
    noise = RNG.normal(size=24) * 0.01
    # 後半に別の球種を投げただけなら、変化とみなさない
    assert trends({"a": kind * 5 + noise}, order, kind)[0].p > 0.05
    t = trends({"a": kind * 5 + noise + order * 0.1, "b": RNG.normal(size=24)}, order, kind)[0]
    assert t.metric == "a" and t.p < 0.05 and t.change > 0
    assert trends({"a": noise[:8]}, order[:8], kind[:8]) is None
