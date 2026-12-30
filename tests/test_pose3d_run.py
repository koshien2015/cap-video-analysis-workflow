"""3D推定の実行と保存。推論器は偽物に差し替える。"""

import json

import numpy as np
import pytest

from cap_game_analysis.backends import Person
from cap_game_analysis.pose3d.lifting import LiftError
from cap_game_analysis.pose3d.run import infer_pitch
from cap_game_analysis.pose3d.skeleton import H36M_NAMES
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.workspace import Workspace, write_json
from helpers import person

J = H36M_NAMES.index


class FakeLifter:
    """奥行きに関節の番号を入れて返す。"""

    max_frames = 243

    def __init__(self, weights="w1", broken=False):
        self.weights, self.broken, self.calls = weights, broken, 0

    def describe(self):
        return {"id": "fake", "revision": "r1", "weights": self.weights}

    def infer(self, model_input):
        self.calls += 1
        out = np.asarray(model_input, dtype=np.float64).copy()
        out[..., 2] = np.arange(17) + 5
        if self.broken:
            out[0, 0, 0] = np.nan
        return out


def hidden_wrist():
    p = person()
    scores = p.scores.copy()
    scores[10] = 0.0
    return Person(p.box, p.box_score, p.keypoints, scores)


@pytest.fixture
def ws(tmp_path):
    ws = Workspace(tmp_path / "games" / "g1")
    save_pose(ws, [person()] + [hidden_wrist()] * 5 + [person()])
    return ws


def save_pose(ws, people):
    track = PoseTrack("pitcher", tuple(PoseSample(600 + i, (600 + i) / 30, 1, p) for i, p in enumerate(people)))
    write_json(ws.pitch_dir("pitch-0001") / "pitcher.pose.json", to_pose_json(track, "pitch-0001", 30.0, "C:/secret/m.mp4", {}))


def files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_元のコマと時刻と座標系を残す(ws):
    got = infer_pitch(ws, "pitch-0001", FakeLifter())
    doc = json.loads(got.path.read_text(encoding="utf-8"))
    assert (doc["schema_version"], doc["video_id"], doc["pitch_id"], doc["role"]) == ("pose3d/0.1", "g1", "pitch-0001", "pitcher")
    assert [f["source_frame"] for f in doc["frames"]] == list(range(600, 607))
    assert doc["frames"][0]["time_sec"] == 20.0
    assert doc["fps_source"] == doc["fps_inference"] == 30.0
    assert doc["joint_names"] == list(H36M_NAMES)
    assert doc["coordinate_system"]["space"] == "root_relative" and doc["coordinate_system"]["unit"] == "normalized"
    assert doc["temporal_mode"] == "offline_bidirectional"


def test_関節は骨盤からの相対で骨盤の位置は別に残す(ws):
    frame = infer_pitch(ws, "pitch-0001", FakeLifter()).document["frames"][0]
    assert frame["joints"][J("pelvis")] == [0, 0, 0]
    assert frame["joints"][J("nose")][2] == J("nose")
    assert frame["root"][2] == 5


def test_推定不能の点はnullにし信頼度と不確実性を混同しない(ws):
    frame = infer_pitch(ws, "pitch-0001", FakeLifter()).document["frames"][3]
    w = J("right_wrist")
    assert frame["joints"][w] is None and frame["observed_2d_confidence"][w] is None
    assert frame["input_state"][w] == "missing" and frame["input_state"][0] == "observed"
    assert frame["model_uncertainty"] == [None] * 17
    assert "missing_joints" in frame["quality_flags"]


def test_骨盤が見えないコマは全部の関節を推定不能にする(ws):
    save_pose(ws, [person()] + [None] * 5 + [person()])
    frame = infer_pitch(ws, "pitch-0001", FakeLifter()).document["frames"][3]
    assert frame["root"] is None and frame["joints"] == [None] * 17


def test_同じ条件なら推論をやり直さない(ws):
    lifter = FakeLifter()
    first = infer_pitch(ws, "pitch-0001", lifter)
    second = infer_pitch(ws, "pitch-0001", lifter)
    assert (first.cached, second.cached, lifter.calls) == (False, True, 1)
    assert first.path == second.path and first.document == second.document


def test_重みか骨格が変われば別の結果として残す(ws):
    paths = {infer_pitch(ws, "pitch-0001", FakeLifter()).path, infer_pitch(ws, "pitch-0001", FakeLifter("w2")).path}
    save_pose(ws, [person(dx=i) for i in range(7)])
    paths.add(infer_pitch(ws, "pitch-0001", FakeLifter()).path)
    assert len(paths) == 3 and all(p.is_file() for p in paths)


def test_もとのファイルを変えず3Dの置き場にだけ書く(ws):
    (ws.root.parent.parent / "inputs.sqlite").write_bytes(b"original")
    root = ws.root.parent.parent
    before = files(root)
    infer_pitch(ws, "pitch-0001", FakeLifter())
    after = files(root)
    assert {k: after[k] for k in before} == before
    assert all("pose3d" in k.parts for k in after.keys() - before.keys())


def test_動画の場所を結果に書かない(ws):
    assert "secret" not in infer_pitch(ws, "pitch-0001", FakeLifter()).path.read_text(encoding="utf-8")


def test_モデルが数でない値を返したら保存しない(ws):
    with pytest.raises(LiftError, match="数でない"):
        infer_pitch(ws, "pitch-0001", FakeLifter(broken=True))
    assert not (ws.pitch_dir("pitch-0001") / "pose3d").exists()


def test_引き伸ばしは条件に含め保存するのは元のコマだけ(ws):
    plain, slow = infer_pitch(ws, "pitch-0001", FakeLifter()), infer_pitch(ws, "pitch-0001", FakeLifter(), stretch=3)
    assert plain.path != slow.path
    assert (slow.document["fps_source"], slow.document["fps_inference"]) == (30.0, 90.0)
    assert slow.document["inference"]["stretch"] == 3
    assert [f["source_frame"] for f in slow.document["frames"]] == list(range(600, 607))


class ScreenLifter(FakeLifter):
    def describe(self):
        return {**super().describe(), "settings": {"normalize": "screen", "root": "input_2d"}}

    def infer(self, model_input):
        out = super().infer(model_input)
        out[..., :2] -= out[:, :1, :2]
        out[..., 2] -= out[:, :1, 2]
        return out


def test_骨盤の位置を出さないモデルは2Dの骨盤を使いそう記録する(ws, monkeypatch):
    monkeypatch.setattr("cap_game_analysis.pose3d.run.probe", lambda path: type("Info", (), {"width": 320, "height": 240}))
    doc = infer_pitch(ws, "pitch-0001", ScreenLifter()).document
    assert doc["preprocess"]["crop_px"] == {"x": 0.0, "y": -40.0, "side": 320.0}
    root = doc["frames"][0]["root"]
    assert [(root[0] + 1) / 2 * 320, (root[1] + 1) / 2 * 320 - 40] == pytest.approx([100, 120], abs=1e-3)
    assert root[2] == 0 and "2D" in doc["coordinate_system"]["root"]


def test_画面の大きさが要るモデルで動画が無ければ断る(ws):
    with pytest.raises(LiftError, match="動画"):
        infer_pitch(ws, "pitch-0001", ScreenLifter())


def test_モデルの上限より長い球は窓に分ける(ws):
    lifter = FakeLifter()
    lifter.max_frames = 6
    got = infer_pitch(ws, "pitch-0001", lifter)
    assert len(got.document["frames"]) == 7 and lifter.calls == 2


@pytest.mark.parametrize("pitch_id", ["pitch-9999", "../g2/pitch-0001"])
def test_骨格の無い球を指定したら断る(ws, pitch_id):
    with pytest.raises(LiftError, match="骨格"):
        infer_pitch(ws, pitch_id, FakeLifter())
