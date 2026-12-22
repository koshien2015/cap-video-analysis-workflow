import csv
import json

import cv2
import numpy as np
import pytest

from cap_game_analysis.cap_cli import main
from cap_game_analysis.captrack import LAST, track_cap
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.video import fingerprint
from cap_game_analysis.workspace import Workspace, write_json
from conftest import stamped
from helpers import person
from test_keyframes import RELEASE, throw

HAND = np.array([150.0, 200.0])
BATTER = (420.0, 120.0, 480.0, 280.0)


def cap_at(k):
    """手元で速く、奥ほど遅い。"""
    return 160 + 240 * (1 - 0.82 ** k), 200 - 60 * (1 - 0.82 ** k)


def scene(k, cap=True, jitter=False):
    image = np.full((360, 640, 3), 90, np.uint8)
    if cap and 1 <= k <= LAST:
        x, y = cap_at(k)
        cv2.circle(image, (round(x), round(y)), 4, (240, 240, 240), -1)
    if jitter:
        # その場で揺れる白い物（審判の顔など）
        cv2.circle(image, (350 + k % 3, 150 + k % 2), 6, (240, 240, 240), -1)
    return image


def track(**kwargs):
    frames = {k: scene(k, **kwargs) for k in range(-25, 45)}
    return track_cap(frames, HAND, 1, {}, BATTER)


def test_手元から奥へ滑らかに動く白い点を追う():
    result = track(jitter=True)
    assert len(result.points) >= 10
    for p in result.points:
        assert np.hypot(p.x - cap_at(p.offset)[0], p.y - cap_at(p.offset)[1]) < 2


def test_その場で揺れるだけの物は軌道にしない():
    assert track(cap=False, jitter=True) is None


def test_後から同じ場所に人が来ても軌道を落とさない():
    frames = {k: scene(k) for k in range(-25, 45)}
    for k in range(LAST + 4, 45):
        frames[k][120:260, 250:420] = 240
    assert len(track_cap(frames, HAND, 1, {}, BATTER).points) >= 10


def test_投げる手より後ろの白い物は軌道にしない():
    frames = {k: scene(k) for k in range(-25, 45)}
    assert track_cap(frames, HAND + [300, 0], 1, {}, BATTER) is None
    assert track_cap(frames, HAND, 1, {}, BATTER) is not None


@pytest.fixture
def ws(tmp_path, video_factory):
    video = video_factory([stamped(i) for i in range(100)])
    w = Workspace(tmp_path / "ws")
    write_json(w.root / "config.used.json", {"game_id": "g", "roles": {
        "pitcher_roi": [0.0, 0.5, 0.4, 0.5], "batter_roi": [0.6, 0.4, 0.3, 0.2]}})
    write_json(w.detection / "pitch-events.json", {"video_id": fingerprint(video), "fps": 30, "events": [
        {"pitch_id": "pitch-0001", "start_frame": 0, "start_sec": 0.0, "end_frame": 80, "is_pitch": True}]})
    pitcher = PoseTrack("pitcher", tuple(PoseSample(i, i / 30, 1, person(wrist=throw(i))) for i in range(80)))
    batter = PoseTrack("batter", tuple(PoseSample(i, i / 30, 2, person(dx=150)) for i in range(80)))
    for role, t in (("pitcher", pitcher), ("batter", batter)):
        write_json(w.pitch_dir("pitch-0001") / f"{role}.pose.json", to_pose_json(t, "pitch-0001", 30, "v", {}))
    return w, video


def test_動画から軌道とページを作り正誤を集計する(ws):
    w, video = ws
    assert main(["--out", str(w.root), "--video", str(video)]) == 0
    cap = json.loads((w.pitch_dir("pitch-0001") / "cap.json").read_text(encoding="utf-8"))
    assert cap["release_frame"] == RELEASE
    assert 'data-id="pitch-0001"' in (w.reports / "cap.html").read_text(encoding="utf-8")
    with (w.reports / "cap-truth.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["pitch_id", "answer"], ["pitch-0001", "wrong"]])
    assert main(["--out", str(w.root), "--evaluate"]) == 0
    assert json.loads((w.reports / "cap-evaluation.json").read_text(encoding="utf-8"))["wrong"] == 1


def test_別の動画と正誤の無い集計は終了コード2(ws, video_factory):
    w, _ = ws
    other = video_factory([stamped(i + 1) for i in range(100)], name="other.mkv")
    assert main(["--out", str(w.root), "--video", str(other)]) == 2
    assert main(["--out", str(w.root), "--evaluate"]) == 2
