import numpy as np
import pytest

from cap_game_analysis.cap_path import fit_path


def _curve(t):
    return 1000 + 9 * t - 0.1 * t * t, 400 + 2 * t + 0.3 * t * t


def _found(n=12, score=0.4):
    return [(t, *_curve(t), score) for t in range(n)]


def test_滑らかな列はそのまま残す():
    path = fit_path(_found())
    assert sorted(path) == list(range(12))
    assert path[5] == pytest.approx(_curve(5), abs=0.5)


def test_離れた誤検出は信頼度が高くても捨て間を曲線で埋める():
    found = _found()
    found[4] = (4, 1200.0, 300.0, 0.95)
    found[8] = (8, 900.0, 520.0, 0.95)
    path = fit_path(found)
    assert path[4] == pytest.approx(_curve(4), abs=2)
    assert path[8] == pytest.approx(_curve(8), abs=2)


def test_止まった物を拾い続けた列は軌道にしない():
    assert fit_path([(t, 1050.0 + t % 2, 420.0, 0.9) for t in range(12)]) == {}


def test_ばらばらな検出や少なすぎる検出からは軌道を作らない():
    rng = np.random.default_rng(3)
    scattered = [(t, *rng.uniform(0, 448, 2), 0.3) for t in range(12)]
    assert fit_path(scattered) == {}
    assert fit_path(_found(3)) == {}


def test_軌道の外側のコマは埋めない():
    found = _found()
    found[0], found[11] = (0, 700.0, 700.0, 0.3), (11, 700.0, 700.0, 0.3)
    assert sorted(fit_path(found)) == list(range(1, 11))
