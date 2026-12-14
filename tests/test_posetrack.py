import json

import numpy as np

from cap_game_analysis.backends import KEYPOINT_NAMES
from cap_game_analysis.posetrack import PoseSample, PoseTrack, from_pose_json, to_pose_json
from helpers import person


def sample_track():
    over = person(score=1.7)
    return PoseTrack("batter", (PoseSample(120, 4.0, 3, over), PoseSample(121, 4.033, None, None)))


def test_PR104が読む形で書き出す():
    data = json.loads(json.dumps(to_pose_json(sample_track(), "pitch-0001", 30.0, "m.mp4", {"b": 1})))
    assert data["schema_version"] == 1
    assert data["meta"]["subject"] == "batter" and data["meta"]["fps"] == 30.0
    first, second = data["frames"]
    assert first["frame_index"] == 120 and first["timestamp_sec"] == 4.0
    assert set(first["keypoints"]) == set(KEYPOINT_NAMES)
    # 信頼度は 0〜1 に丸め、元の値は raw_scores に残す
    assert all(v[2] <= 1 for v in first["keypoints"].values())
    assert first["raw_scores"][0] == 1.7
    assert second["keypoints"]["nose"] == [None, None, 0.0]
    assert data["meta"]["observed_rate"] == 0.5


def test_書き出した結果から読み戻せる():
    track = sample_track()
    back = from_pose_json(to_pose_json(track, "p", 30.0, "m.mp4", {}))
    assert [s.frame_index for s in back.samples] == [120, 121]
    assert back.samples[1].person is None
    assert np.allclose(back.samples[0].person.keypoints, track.samples[0].person.keypoints, atol=0.01)
    assert back.samples[0].person.scores[0] == 1.7
