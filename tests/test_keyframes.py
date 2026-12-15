import pytest

from cap_game_analysis.config import RoleConfig
from cap_game_analysis.keyframes import find_release, home_direction
from cap_game_analysis.posetrack import PoseSample, PoseTrack
from helpers import person

# 腰の中点は (100, 120)、胴長 S は 60px
RELEASE = 40


def track(wrist_at, count=70, **kwargs):
    return PoseTrack("pitcher", tuple(
        PoseSample(i, i / 30, 1, person(wrist=wrist_at(i), **kwargs)) for i in range(count)))


def throw(i, release=RELEASE, sign=1):
    """10フレームで後ろから前へ振り、離した後は下へ戻す。"""
    if i < release - 10:
        return (100, 130)
    if i <= release:
        return (100 + sign * (-50 + 13 * (i - release + 10)), 60)
    return (100 + sign * 20, 110)


def test_腕が前へ伸び切ったフレームをリリースにする():
    r = find_release(track(throw), 1)
    assert (r.frame, r.throwing_hand, r.reason) == (RELEASE, "right", None)
    assert 0 < r.confidence <= 1


def test_打者が左にいる映像でも向きをそろえて見つける():
    assert find_release(track(lambda i: throw(i, sign=-1)), -1).frame == RELEASE


def test_腕を後ろへ速く引く動きは拾わない():
    back = track(lambda i: (100 - 20 * min(max(i - 30, 0), 5), 60))
    r = find_release(back, 1)
    assert r.frame is None and "見つからない" in r.reason


def test_両手をそろえて前へ出す構えは拾わない():
    samples = []
    for i in range(70):
        p = person(wrist=throw(i))
        p.keypoints[9] = p.keypoints[10] + [5, 0]
        samples.append(PoseSample(i, i / 30, 1, p))
    assert find_release(PoseTrack("pitcher", tuple(samples)), 1).frame is None


def test_区間の端で切れた投球はフレームを出さない():
    r = find_release(track(throw, count=RELEASE + 1), 1)
    assert r.frame is None and "端" in r.reason


@pytest.mark.parametrize("value,direction", [(None, 1), (PoseTrack("pitcher", ()), 1), (track(throw), None),
                                             (track(throw, score=0.1), 1)])
def test_材料が足りなければ理由を付けて空にする(value, direction):
    r = find_release(value, direction)
    assert r.frame is None and r.reason and r.throwing_hand is None


def test_打者の方向は範囲の位置から決める():
    left, right = (0.0, 0.5, 0.4, 0.5), (0.6, 0.4, 0.3, 0.2)
    assert home_direction(RoleConfig(left, right)) == 1
    assert home_direction(RoleConfig(right, left)) == -1
    assert home_direction(RoleConfig(left, None)) is None
