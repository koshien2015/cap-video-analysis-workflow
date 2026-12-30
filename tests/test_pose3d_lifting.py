"""2D骨格から、3D推定モデルへの入力を作るところ。"""

import numpy as np
import pytest

from cap_game_analysis.pose3d.lifting import LiftError, prepare
from cap_game_analysis.pose3d.skeleton import H36M_NAMES, to_h36m
from cap_game_analysis.backends import KEYPOINT_NAMES, Person
from cap_game_analysis.posetrack import PoseSample, PoseTrack
from helpers import STANDING, person

J = H36M_NAMES.index
K = KEYPOINT_NAMES.index


def track(people, first=1000, fps=30.0):
    return PoseTrack("pitcher", tuple(PoseSample(first + i, (first + i) / fps, 1, p) for i, p in enumerate(people)))


def without(name, dx=0.0):
    p = person(dx=dx)
    points, scores = p.keypoints.copy(), p.scores.copy()
    points[K(name)], scores[K(name)] = (-500, -500), 0.1
    return Person(p.box, p.box_score, points, scores)


def test_左右を入れ替えずにH36Mの並びへ移す():
    p = person()
    points, _ = to_h36m(p.keypoints[None], p.scores[None])
    for name in ("right_hip", "right_knee", "right_ankle", "left_hip", "left_knee", "left_ankle", "nose",
                 "left_shoulder", "left_elbow", "left_wrist", "right_shoulder", "right_elbow", "right_wrist"):
        assert tuple(points[0, J(name)]) == STANDING[name], name


def test_COCOに無い点は元の点の中点から作る():
    p = person()
    points, _ = to_h36m(p.keypoints[None], p.scores[None])
    assert tuple(points[0, J("pelvis")]) == (100, 120)
    assert tuple(points[0, J("neck")]) == (100, 60)
    assert tuple(points[0, J("spine")]) == (100, 90)
    assert tuple(points[0, J("head")]) == (100, 36)


def test_合成した点の信頼度は元の点の最小():
    p = person()
    scores = p.scores.copy()
    scores[K("left_hip")] = 0.4
    _, found = to_h36m(p.keypoints[None], scores[None])
    assert found[0, J("pelvis")] == 0.4 and found[0, J("spine")] == 0.4
    assert found[0, J("right_hip")] == 0.9


def test_入力は縦横比を保って正負1の範囲に収める():
    got = prepare(track([person(), person(dx=10)]), fps=30.0)
    xy = got.model_input[..., :2]
    assert np.abs(xy).max() == pytest.approx(1.0)
    points = got.to_pixels(xy)
    assert points[1, J("right_wrist")] == pytest.approx([132, 110], abs=1e-4)
    assert list(got.frames) == [1000, 1001]


def test_画面の幅で正規化する公式の式と同じ値にもできる():
    got = prepare(track([person(), person(dx=10)]), fps=30.0, screen=(320, 240))
    x, y = STANDING["right_wrist"]
    assert got.model_input[0, J("right_wrist"), :2] == pytest.approx([x / 320 * 2 - 1, y / 320 * 2 - 240 / 320])
    assert got.to_pixels(got.model_input[0, J("right_wrist"), :2]) == pytest.approx([x, y], abs=1e-4)


def test_短い欠損は前後から補い補ったことを残す():
    got = prepare(track([person(), without("right_wrist", 5), person(dx=10)]), fps=30.0)
    w = J("right_wrist")
    assert got.to_pixels(got.model_input[1, w, :2]) == pytest.approx([127, 110], abs=1e-4)
    assert got.state[1][w] == "interpolated" and got.state[0][w] == "observed"
    assert np.isnan(got.observed_confidence[1, w])


def test_低信頼の点は切り抜きの大きさに影響しない():
    clean = prepare(track([person()] * 3), fps=30.0)
    noisy = prepare(track([person(), without("right_wrist"), person()]), fps=30.0)
    assert noisy.crop == clean.crop


def test_長い欠損は推定不能とする():
    got = prepare(track([person()] + [without("right_wrist")] * 4 + [person()]), fps=30.0)
    assert [s[J("right_wrist")] for s in got.state] == ["observed"] + ["missing"] * 4 + ["observed"]
    assert np.isfinite(got.model_input).all()


def test_欠損の長さは秒で測るので60fpsでは倍のコマまで補う():
    people = [person()] + [without("right_wrist")] * 6 + [person()]
    assert prepare(track(people, fps=60.0), fps=60.0).state[3][J("right_wrist")] == "interpolated"
    assert prepare(track(people), fps=30.0).state[3][J("right_wrist")] == "missing"


def test_端の欠損は片側しか無いので補わない():
    got = prepare(track([without("right_wrist"), person(), person()]), fps=30.0)
    assert got.state[0][J("right_wrist")] == "missing"


def test_人が写らないコマも番号と時刻を保つ():
    got = prepare(track([person(), None, person()]), fps=30.0)
    assert list(got.frames) == [1000, 1001, 1002]
    assert set(got.state[1]) == {"interpolated"}


def test_一度も見えない関節があれば推定しない():
    with pytest.raises(LiftError, match="right_wrist"):
        prepare(track([without("right_wrist")] * 3), fps=30.0)


def test_頭は一度も見えなくても推定する():
    got = prepare(track([without("left_eye")] * 3), fps=30.0)
    assert {s[J("head")] for s in got.state} == {"missing"}
    # 鼻の位置で代えるが、信頼度は0で渡す
    assert got.model_input[0, J("head"), 2] == 0


def test_コマが飛んでいたら推定しない():
    broken = PoseTrack("pitcher", (PoseSample(1, 0.0, 1, person()), PoseSample(3, 0.1, 1, person())))
    with pytest.raises(LiftError, match="連続"):
        prepare(broken, fps=30.0)
