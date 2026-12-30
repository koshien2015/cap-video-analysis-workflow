"""推定結果を、リリース付近の信頼性で測る。"""

import numpy as np
import pytest

from cap_game_analysis.pose3d.quality import agreement, elbow_angles, facing, measure, summarize, usable
from cap_game_analysis.pose3d.run import infer_pitch
from cap_game_analysis.pose3d.skeleton import H36M_NAMES
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.workspace import Workspace, write_json
from helpers import person

J = H36M_NAMES.index
FPS, FIRST, RELEASE = 30.0, 600, 640


class Shrinking:
    """リリースの前後だけ、投げる腕を肩に向けて縮める。"""

    max_frames = 243

    def __init__(self, keep):
        self.keep = keep

    def describe(self):
        return {"id": "fake", "revision": "r", "weights": str(self.keep)}

    def infer(self, x):
        out = np.array(x, dtype=np.float64)
        out[..., 2] = 0
        near, shoulder = slice(RELEASE - FIRST - 8, RELEASE - FIRST + 6), J("right_shoulder")
        for name in ("right_elbow", "right_wrist"):
            out[near, J(name)] = out[near, shoulder] + (out[near, J(name)] - out[near, shoulder]) * self.keep
        return out


def measured(tmp_path, keep):
    track = PoseTrack("pitcher", tuple(PoseSample(FIRST + i, (FIRST + i) / FPS, 1, person()) for i in range(60)))
    ws = Workspace(tmp_path / "g")
    write_json(ws.pitch_dir("pitch-0001") / "pitcher.pose.json", to_pose_json(track, "pitch-0001", FPS, "m.mp4", {}))
    return measure(infer_pitch(ws, "pitch-0001", Shrinking(keep)).document, track, RELEASE, "right")


def test_腕が縮まなければ差は無く長さの比は1(tmp_path):
    got = measured(tmp_path, 1.0)
    assert got["wrist_gap_pct"] == pytest.approx(0, abs=1e-2)
    assert got["arm_ratio"] == pytest.approx(1, abs=1e-3)
    assert got["calm_depth_jitter"] == pytest.approx(0, abs=1e-6)


def test_腕が半分に縮めば長さの比に表れる(tmp_path):
    got = measured(tmp_path, 0.5)
    assert got["arm_ratio"] == pytest.approx(0.5, abs=1e-3)
    assert got["wrist_gap_pct"] > 5


def test_肘の角度は伸びて180度直角で90度():
    s, e = np.array([[0.0, 0, 0]]), np.array([[1.0, 0, 0]])
    assert elbow_angles(s, e, np.array([[2.0, 0, 0]])) == pytest.approx([180])
    assert elbow_angles(s, e, np.array([[1.0, 0, 3]])) == pytest.approx([90])


def test_肩の向きは画面の右を0度とし奥へ回ると増える():
    left, right = np.zeros((3, 3)), np.array([[1.0, 0, 0], [0, 0, 1], [0, 0, -1]])
    assert facing(left, right) == pytest.approx([0, 90, -90])


def test_踏み出し足の奥行きと前傾は胴の長さと角度で測る(tmp_path):
    got = measured(tmp_path, 1.0)
    assert got["foot_lead"] == 0 and got["trunk_forward_deg"] == 0
    assert got["foot_lead_shift"] == 0 and got["shoulder_yaw_deg"] == 0


def test_2つのモデルの一致は球の並びの相関と差で示す():
    a = {f"p{i}": {"foot_lead": float(i)} for i in range(5)}
    b = {f"p{i}": {"foot_lead": 2.0 * i + 1} for i in range(4)} | {"p4": {"foot_lead": None}}
    got = agreement(a, b)["foot_lead"]
    assert got == {"n": 4, "correlation": 1.0, "median_difference": 2.5}


def test_一致は球が少なければ出さない():
    assert agreement({"p": {"foot_lead": 1.0}}, {"p": {"foot_lead": 2.0}})["foot_lead"]["correlation"] is None


@pytest.mark.parametrize(("shift", "correlation", "expected"), [(0.1, 0.8, True), (0.3, 0.8, False), (0.1, 0.6, False), (0.1, None, False), (None, 0.8, False)])
def test_使える候補はずれに強く2つのモデルで並びが合う指標だけ(shift, correlation, expected):
    row = {"foot_lead": {"n": 9, "median": 1.0, "sd": 0.2}, "foot_lead_shift": {"n": 9, "median": shift, "sd": 0.1}}
    assert usable("foot_lead", row, row, {"foot_lead": {"correlation": correlation}}) is expected


def test_長さ0の腕と欠けた点の角度は数でない値にする():
    zero = np.zeros((1, 3))
    assert np.isnan(elbow_angles(zero, zero, zero + 1)).all()
    assert np.isnan(elbow_angles(zero, zero + 1, zero + np.nan)).all()


def test_リリースが端に近く測れない球は欠損にする(tmp_path):
    track = PoseTrack("pitcher", tuple(PoseSample(FIRST + i, (FIRST + i) / FPS, 1, person()) for i in range(60)))
    ws = Workspace(tmp_path / "g")
    write_json(ws.pitch_dir("pitch-0001") / "pitcher.pose.json", to_pose_json(track, "pitch-0001", FPS, "m.mp4", {}))
    got = measure(infer_pitch(ws, "pitch-0001", Shrinking(1.0)).document, track, FIRST + 1, "right")
    assert set(got.values()) == {None}


def test_集計は中央値と球の数を出し欠損を数えない():
    got = summarize([{"arm_ratio": 0.5, "elbow_deg": 90.0}, {"arm_ratio": 0.7, "elbow_deg": 110.0}, {"arm_ratio": None, "elbow_deg": None}])
    assert got["arm_ratio"] == {"n": 2, "median": 0.6, "sd": pytest.approx(0.1414, abs=1e-4)}
