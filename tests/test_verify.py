from cap_game_analysis.config import VerifyConfig
from cap_game_analysis.posetrack import PoseSample, PoseTrack
from cap_game_analysis.verify import peak_wrist_speed, verify
from helpers import person

FPS = 30.0
CONFIG = VerifyConfig(min_wrist_speed=6.0, min_observed_rate=0.5, review_band=0.3)


def track(step_px: float, frames: int = 30, missing=()):
    # 胴長 S は 60px。手首が 1フレームに step_px 動く
    samples = [
        PoseSample(i, i / FPS, 1, None if i in missing else person(wrist=(122 + step_px * i, 110)))
        for i in range(frames)
    ]
    return PoseTrack("pitcher", tuple(samples))


def test_手首の最高速度は胴長毎秒で測りその時刻をリリースの候補にする():
    samples = [PoseSample(i, i / FPS, 1, person(wrist=(122 + (60 if i >= 10 else 2 * i), 110))) for i in range(20)]
    speed, frame = peak_wrist_speed(PoseTrack("pitcher", tuple(samples)))
    # 9→10 フレームで 60 − 18 = 42px 動く
    assert abs(speed - (42 / 60) * FPS) < 1e-9
    assert frame == 10


def test_速く振れば投球で遅ければ投球ではない():
    fast, slow = verify(track(30), CONFIG), verify(track(2), CONFIG)
    assert fast.is_pitch and not fast.needs_review and fast.confidence > 0.9
    assert not slow.is_pitch and slow.confidence > 0.9


def test_しきい値の近くは要確認():
    near = verify(track(12.5), CONFIG)
    assert near.needs_review
    assert "しきい値" in near.reasons[0]


def test_投手が半分以上写らなければ投球にせず要確認():
    result = verify(track(30, missing=set(range(0, 30, 2)) | {1, 3, 5, 7, 9, 11}), CONFIG)
    assert not result.is_pitch and result.needs_review


def test_投手がいなければ要確認():
    assert verify(None, CONFIG).needs_review
    empty = PoseTrack("pitcher", tuple(PoseSample(i, i / FPS, None, None) for i in range(5)))
    assert not verify(empty, CONFIG).is_pitch


def test_欠番をまたいだ速度は測らない():
    samples = (PoseSample(0, 0.0, 1, person()), PoseSample(5, 5 / FPS, 1, person(wrist=(400, 110))))
    assert peak_wrist_speed(PoseTrack("pitcher", samples)) == (None, None)
