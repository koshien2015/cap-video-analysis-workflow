import numpy as np
import pytest

from cap_game_analysis.backends import Person
from cap_game_analysis.camera import solve_camera
from cap_game_analysis.cap_cli import run
from cap_game_analysis.catch import CATCH_FILE, Hands, behind_of, catch_offset, extend, follow_catcher, observe
from cap_game_analysis.config import MarksConfig
from cap_game_analysis.course import read_points
from cap_game_analysis.workspace import read_json
from helpers import person
from test_cap_detector import _moving, game  # noqa: F401
from test_captrack import ws  # noqa: F401
from test_keyframes import RELEASE

WIDTH = 400


def _at(k):
    return 100.0 + 10 * k, 200.0


def _path(last, step=1):
    return {k: _at(k / step) for k in range(4 * step, last * step + 1, step)}


def _hands(x, frames, y=200.0):
    """手首と指先が同じ高さに並ぶ手が、ずっと x にある。"""
    return {k: ((np.array([x, y]), np.array([x + 5, y])),) for k in frames}


def test_軌道が手に届いた最初のコマを捕球とする():
    assert catch_offset(_path(20), _hands(292, range(8, 33)), WIDTH, 1) == 18


def test_手に届く直前で見失っても曲線の続きで決める():
    assert catch_offset(_path(16), _hands(292, range(8, 33)), WIDTH, 1) == 18
    assert catch_offset(_path(15), _hands(292, range(8, 33)), WIDTH, 1) is None


def test_60fpsでも同じ時刻を選ぶ():
    assert catch_offset(_path(20, 2), _hands(292, range(16, 65, 2)), WIDTH, 2) == 36


def test_手の前を通っただけの早いコマは使わず軌道の最後を使う():
    hands: Hands = {k: ((np.array([100.0, 200]), np.array([400.0, 200])),) for k in range(8, 33)}
    assert catch_offset(_path(19), hands, WIDTH, 1) == 19


def test_手から離れたままの球と手の見えない球は決めない():
    assert catch_offset(_path(20), _hands(292, range(8, 33), y=260), WIDTH, 1) is None
    assert catch_offset(_path(20), {}, WIDTH, 1) is None
    assert catch_offset({}, _hands(292, range(8, 33)), WIDTH, 1) is None


def test_曲線の続きに乗る検出だけで軌道を延ばす():
    later = [(k, *_at(k), 0.5) for k in range(21, 25)]
    assert max(extend(_path(20), later, 1)) == 24
    assert max(extend(_path(20), [(21, 900.0, 0.0, 0.9), (22, 900.0, 0.0, 0.9), *later[2:]], 1)) == 20
    assert max(extend(_path(20), [(21, 900.0, 0.0, 0.9), *later[1:]], 1)) == 24
    assert extend({}, later, 1) == {}


def _person(x, top, bottom, width=60):
    return Person((x - width / 2, top, x + width / 2, bottom), 0.9, np.zeros((17, 2)), np.ones(17))


def test_捕手は頭が最も低い人で手前の投手と途中で入れ替わる人は選ばない():
    catcher, umpire, pitcher = _person(200, 180, 280), _person(230, 60, 280), _person(100, 250, 400, 200)
    seen = {k: [umpire, pitcher, catcher] for k in range(8, 14)} | {14: [umpire, pitcher], 15: [umpire, catcher]}
    found = follow_catcher(seen, (400, 300), 400)
    assert all(found[k] is catcher for k in (8, 13, 15)) and 14 not in found
    assert follow_catcher({8: [pitcher], 9: []}, (400, 300), 400) == {}


MARKS = MarksConfig(rubber=((0.2526, 0.9315), (0.413, 0.962)), plate=((0.572, 0.489), (0.655, 0.494)))


def test_足元の位置からベースの何m後ろにいるかを出す():
    camera = solve_camera(MARKS, (1920, 1080))
    points = np.zeros((17, 2))
    points[15], points[16] = camera.project(np.array([[-0.3, 2.0, 0.08], [0.3, 2.0, 0.08]]))
    seen = {k: Person((0, 0, 1, 1), 1, points, np.ones(17)) for k in range(8, 20)}
    assert behind_of(seen, camera, 1) == pytest.approx(2.0, abs=0.01)
    points[15:] = camera.project(np.array([[0, -4.0, 0.08], [0, -4.0, 0.08]]))
    assert behind_of(seen, camera, 1) is None  # ベースより手前なら、ほかの人の足


class Pose:
    """切り出した範囲の (x, y) に両手を置いた捕手だけを返す。"""

    def __init__(self, wrist):
        self.wrist, self.calls = np.array(wrist, float), 0

    def describe(self):
        return {}

    def infer(self, frame, select=None):
        self.calls += 1
        keypoints = np.zeros((17, 2))
        keypoints[[7, 8]] = keypoints[[9, 10]] = self.wrist
        x, y = self.wrist
        found = Person((x - 20, y - 20, x + 20, y + 60), 0.9, keypoints, np.ones(17))
        return [found] if select is None or select(found.box) else []


def test_切り出した範囲の位置を元の動画の位置に直して比べる():
    frames = {k: np.zeros((1080, 1920, 3), np.uint8) for k in range(33)}
    view = (1000, 200, 400, 300)
    path = {k: (1000.0 + 10 * k, 350.0) for k in range(4, 21)}
    pose = Pose((180 + 100, 150 + 100))  # 切り出しは、左上を view より幅と高さの 1/4、1/3 だけ広げる
    seen = observe(frames, view, path, 30, pose, solve_camera(MARKS, (1920, 1080)))
    assert seen.offset == 17
    assert pose.calls == 22 - 8 + 1  # 軌道の最後の2コマ後より先は、推定しない


def test_解析では捕球のコマを元の動画の番号で書き出しベース付近の軌道は変えない(game):  # noqa: F811
    w, video = game
    _moving.count = 0
    run(w, video, lambda m: None, _moving)
    before = read_points(w.reports / "cap-auto.csv")
    assert not (w.reports / CATCH_FILE).exists()
    _moving.count = 0
    run(w, video, lambda m: None, _moving, pose=Pose((10, 10)))
    assert read_points(w.reports / "cap-auto.csv") == before
    written = read_json(w.reports / CATCH_FILE)
    assert set(written) == {"version", "behind_m", "frames"}
    assert all(frame > RELEASE for frame in written["frames"].values())
