import numpy as np

from cap_game_analysis.activity import activity_series, find_candidates
from cap_game_analysis.config import ActivityConfig

# smooth_sec を小さくして平滑化しない（番号をそのまま確かめるため）
CONFIG = ActivityConfig(smooth_sec=0.01, merge_gap_sec=0.5, pre_sec=0.2, post_sec=0.2, max_window_sec=3.0)


def gray_frames(n, moving=range(0), cut_at=None):
    frames = []
    for i in range(n):
        f = np.full((120, 160), 80, np.uint8)
        if cut_at is not None and i >= cut_at:
            f[:] = 200
        if i in moving:
            x = 10 + (i % 10) * 12
            f[40:80, x:x + 20] = 255
        frames.append(f)
    return frames


def test_動く物がある区間だけ動きの量が出る():
    activity, cuts = activity_series(gray_frames(60, moving=range(20, 35)), None, CONFIG)
    assert cuts == []
    assert activity[:20].sum() == 0
    assert activity[22:35].min() > 0
    assert activity[40:].sum() == 0


def test_画面全体が変わったら場面の切り替わりにして動きに数えない():
    activity, cuts = activity_series(gray_frames(40, cut_at=20), None, CONFIG)
    assert cuts == [20]
    assert activity.sum() == 0


def test_範囲の外の動きは数えない():
    frames = gray_frames(40, moving=range(10, 30))
    activity, _ = activity_series(frames, (0.0, 0.0, 1.0, 0.2), CONFIG)
    assert activity.sum() == 0


def burst(total, *spans, level=500.0):
    a = np.zeros(total)
    for s, e in spans:
        a[s:e] = level
    return a


def test_離れた2つの動きは別の候補で前後に余白を付ける():
    found = find_candidates(burst(300, (30, 60), (150, 180)), 30, CONFIG)
    assert [c.onset_frame for c in found] == [30, 150]
    assert found[0].start_frame == 24 and found[0].end_frame == 66


def test_近い動きはひとつの候補にまとめる():
    found = find_candidates(burst(300, (30, 60), (70, 90)), 30, CONFIG)
    assert len(found) == 1 and found[0].end_frame == 96


def test_候補は場面の切り替わりをまたがない():
    found = find_candidates(burst(300, (30, 60)), 30, CONFIG, cuts=[28, 62])
    assert (found[0].start_frame, found[0].end_frame) == (28, 62)


def test_長い動きは上限の長さで切る():
    # 中央値を基準にするので、動きが全体の半分を超える映像では候補が出ない（既知の限界）
    found = find_candidates(burst(600, (30, 250)), 30, CONFIG)
    assert found[0].end_frame - found[0].start_frame == 90


def test_余白で重なる候補は重ならないように切る():
    config = ActivityConfig(smooth_sec=0.01, merge_gap_sec=0.1, pre_sec=1.0, post_sec=1.0)
    found = find_candidates(burst(300, (30, 40), (60, 70)), 30, config)
    assert len(found) == 2
    assert found[0].end_frame <= found[1].start_frame
    assert found[1].onset_frame == 60


def test_動きが無ければ候補は無い():
    assert find_candidates(np.zeros(100), 30, CONFIG) == []
    assert find_candidates(np.zeros(0), 30, CONFIG) == []
