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


def test_手首の最高速度は3つ続いた速さの中央値で測りその時刻をリリースの候補にする():
    # 10〜13 フレームで 1フレームに 30px 動く（S=60px なので 15 S/秒）。それ以外は止まっている
    def x(i):
        return 122 + 30 * min(max(i - 9, 0), 4)
    samples = [PoseSample(i, i / FPS, 1, person(wrist=(x(i), 110))) for i in range(20)]
    speed, frame = peak_wrist_speed(PoseTrack("pitcher", tuple(samples)))
    assert abs(speed - 30 / 60 * FPS) < 1e-9
    assert 10 <= frame <= 13


def test_1フレームだけ飛んで戻る点も飛んだまま戻らない点も速さに数えない():
    out_and_back = [PoseSample(i, i / FPS, 1, person(wrist=(400 if i == 10 else 122, 110))) for i in range(20)]
    step = [PoseSample(i, i / FPS, 1, person(wrist=(400 if i >= 10 else 122, 110))) for i in range(20)]
    for samples in (out_and_back, step):
        speed, _ = peak_wrist_speed(PoseTrack("pitcher", tuple(samples)))
        assert speed < 1e-9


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
