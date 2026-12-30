import numpy as np
import pytest

from cap_game_analysis.trajectory import END_SPEED, Pace, fly, pace_of
from test_course import CAMERA, MARKS

START = -(MARKS.distance_m - 1)
RELEASE = 100


def _speed(pace: Pace, t: float) -> float:
    return (pace.depth(t + 1e-5) - pace.depth(t - 1e-5)) / 2e-5


def _side(t):
    return 0.2 - 0.3 * t - 0.4 * t * t


def _height(t):
    return 1.3 + 0.5 * t - 2.0 * t * t


def _seen(pace: Pace, fps: float, last: float) -> dict[int, tuple[float, float]]:
    """pace で進む球を、画面上の位置にする。"""
    found = {}
    for k in range(1, round(last * fps) + 1):
        t = k / fps
        px = CAMERA.project(np.array([_side(t), pace.depth(t), _height(t)]))[0]
        found[RELEASE + k] = (float(px[0]), float(px[1]))
    return found


def test_捕球が分からない球は決めた時刻にベースへ届く():
    pace = pace_of(MARKS, None)
    assert pace.depth(0) == pytest.approx(START)
    assert pace.arrival == MARKS.arrival_sec and pace.depth(pace.arrival) == pytest.approx(0, abs=1e-9)


def test_徐々に減速しベースでは初速の決めた割合になる():
    pace = pace_of(MARKS, None)
    speeds = [_speed(pace, t) for t in np.linspace(0, pace.arrival, 9)]
    assert all(a > b for a, b in zip(speeds, speeds[1:]))
    assert speeds[-1] / speeds[0] == pytest.approx(END_SPEED, abs=1e-3)
    assert pace.depth(pace.arrival / 2) > START / 2  # 前半に速く進むので、等速より先にいる


def test_捕球のコマが分かれば投捕間を飛んだ所で捕ったとみなす():
    pace = pace_of(MARKS, 0.7)
    assert pace.depth(0.7) == pytest.approx(START + MARKS.distance_m)
    assert pace.depth(pace.arrival) == pytest.approx(0, abs=1e-9)
    assert 0.7 * abs(START) / MARKS.distance_m > pace.arrival > 0.5  # 等速の場合より早く着く


@pytest.mark.parametrize("fps", [30, 60])
@pytest.mark.parametrize("caught", [None, 0.7])
def test_減速する球の位置を元に戻しベースで止める(fps, caught):
    pace = pace_of(MARKS, caught)
    flight = fly(_seen(pace, fps, pace.arrival + 0.05), RELEASE, fps, CAMERA, MARKS, caught, None)
    assert flight.timed is (caught is not None) and flight.arrival == pytest.approx(pace.arrival, abs=1e-3)
    assert flight.path[-1][0] == pytest.approx(pace.arrival, abs=1e-3) and flight.path[-1][2] == pytest.approx(0, abs=1e-3)
    assert len(flight.path) >= 14
    for t, x, y, z in flight.path:
        assert (x, y, z) == pytest.approx((_side(t), pace.depth(t), _height(t)), abs=0.01)


def test_見えた範囲の外へは延ばさない():
    pace = pace_of(MARKS, 0.7)
    flight = fly(_seen(pace, 30, 0.4), RELEASE, 30, CAMERA, MARKS, 0.7, None)
    assert flight.path[0][0] == pytest.approx(1 / 30, abs=1e-3)
    assert flight.path[-1][0] == pytest.approx(0.4, abs=1e-3) and flight.path[-1][2] < -0.5


def test_リリースのときの手の位置を軌道の始まりとして添える():
    points = _seen(pace_of(MARKS, None), 30, 0.5)
    hand = CAMERA.project(np.array([0.4, START, 1.5]))[0]
    flight = fly(points, RELEASE, 30, CAMERA, MARKS, None, None, (float(hand[0]), float(hand[1])))
    assert flight.release == pytest.approx((0.4, START, 1.5), abs=0.01)
    assert fly(points, RELEASE, 30, CAMERA, MARKS, None, None).release is None


def test_床に着いた後と少なすぎる点では軌道を出さない():
    points = _seen(pace_of(MARKS, None), 30, 0.5)
    assert fly(points, RELEASE, 30, CAMERA, MARKS, None, RELEASE + 8).path[-1][0] == pytest.approx(7 / 30, abs=1e-3)
    assert fly(points, RELEASE, 30, CAMERA, MARKS, None, RELEASE + 7) is None
    assert fly({}, RELEASE, 30, CAMERA, MARKS, None, None) is None
