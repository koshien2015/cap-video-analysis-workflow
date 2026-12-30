"""時間の引き伸ばしと、長い入力の窓分け。"""

import numpy as np
import pytest

from cap_game_analysis.pose3d.lifting import LiftError
from cap_game_analysis.pose3d.windows import infer_long


def moving(count):
    x = np.zeros((count, 17, 3))
    x[..., 0] = np.linspace(-1, 1, count)[:, None] + np.arange(17) / 100
    x[..., 2] = np.sin(np.arange(count) / 9)[:, None] + np.arange(17) / 10
    return x


class Recorder:
    """入力をそのまま返す。奥行きは、本物と同じく窓の最初の骨盤を0にする。"""

    def __init__(self, max_frames=243):
        self.max_frames, self.lengths = max_frames, []

    def infer(self, x):
        self.lengths.append(len(x))
        out = np.array(x, dtype=np.float64)
        out[..., 2] -= out[0, 0, 2]
        return out


def test_引き伸ばして推定し元のコマだけを返す():
    lifter, x = Recorder(), moving(10)
    out = infer_long(lifter, x, stretch=3)
    assert lifter.lengths == [28]
    assert out[..., :2] == pytest.approx(x[..., :2])


@pytest.mark.parametrize(("count", "stretch"), [(243, 1), (244, 1), (360, 1), (360, 4), (89, 6)])
def test_窓に分けてもつなぎ目がずれず奥行きもそろう(count, stretch):
    lifter, x = Recorder(), moving(count)
    out = infer_long(lifter, x, stretch)
    assert max(lifter.lengths) <= 243 and out.shape == x.shape
    expected = x.copy()
    expected[..., 2] -= x[0, 0, 2]
    assert out == pytest.approx(expected, abs=1e-5)


def test_上限以下なら1回で推定する():
    lifter = Recorder()
    infer_long(lifter, moving(243), 1)
    assert lifter.lengths == [243]


@pytest.mark.parametrize("stretch", [0, -1, 1.5])
def test_引き伸ばしは1以上の整数だけ(stretch):
    with pytest.raises(LiftError, match="整数"):
        infer_long(Recorder(), moving(5), stretch)
