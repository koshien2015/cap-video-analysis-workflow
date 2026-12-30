"""3Dの骨格を映像と見比べるページ。"""

import json
import re

import pytest

from cap_game_analysis.inputs import inputs_path, open_inputs
from cap_game_analysis.pose3d.run import infer_pitch
from cap_game_analysis.pose3d.viewer import record_failure, write_view
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.workspace import Workspace, write_json
from helpers import person
from test_pose3d_run import FakeLifter, hidden_wrist

IDS = ("pitch-0001", "pitch-0002")


def save(ws, pid, people):
    track = PoseTrack("pitcher", tuple(PoseSample(600 + i, (600 + i) / 30, 1, p) for i, p in enumerate(people)))
    write_json(ws.pitch_dir(pid) / "pitcher.pose.json", to_pose_json(track, pid, 30.0, "C:/secret/m.mp4", {}))


@pytest.fixture
def ws(tmp_path):
    ws = Workspace(tmp_path / "games" / "g1")
    write_json(ws.detection / "pitch-events.json", {"fps": 30.0, "events": [
        {"pitch_id": p, "is_pitch": True, "start_frame": 600, "end_frame": 607, "start_sec": 20} for p in IDS]})
    write_json(ws.root / "config.json", {"roles": {"pitcher_roi": [0.0, 0.0, 0.4, 1.0], "batter_roi": [0.6, 0.0, 0.4, 1.0]}})
    for pid in IDS:
        save(ws, pid, [person()] + [hidden_wrist()] * 5 + [person()])
    with open_inputs(inputs_path(ws)) as db:
        db.execute("INSERT INTO release_fixes (game_id, pitch_id, release_frame) VALUES ('g1', 'pitch-0001', 604)")
        db.execute("INSERT INTO pitch_results (game_id, pitch_id, outcome, pitch_type, memo) VALUES ('g1', 'pitch-0001', 'ball', 2, '</script>秘密のメモ')")
    return ws


def index(path):
    return json.loads(path.read_text(encoding="utf-8").split('id="data">')[1].split("</script>")[0])


def pitch(path, pid):
    text = (path.parent / "pose3d-view" / f"{pid}.js").read_text(encoding="utf-8")
    return json.loads(re.fullmatch(r'POSE3D\["[^"]+"\]=(.*);\n', text, re.S).group(1))


def test_推定済みと未解析を分けて載せる(ws):
    infer_pitch(ws, "pitch-0001", FakeLifter(), stretch=3)
    path = write_view(ws)
    first, second = index(path)["pitches"]
    assert first["id"] == "pitch-0001" and first["runs"] == {"fake x3": "ok"}
    assert second["runs"] == {"fake x3": "none"}
    assert index(path)["runs"] == ["fake x3"]


def test_骨格が変わった結果は古いと示し新しい結果があればそちらを使う(ws):
    infer_pitch(ws, "pitch-0001", FakeLifter())
    save(ws, "pitch-0001", [person(dx=i) for i in range(7)])
    assert index(write_view(ws))["pitches"][0]["runs"] == {"fake x1": "stale"}
    infer_pitch(ws, "pitch-0001", FakeLifter())
    assert index(write_view(ws))["pitches"][0]["runs"] == {"fake x1": "ok"}


def test_失敗は理由と一緒に載せ成功すれば消える(ws):
    record_failure(ws, "pitch-0002", "fake", 1, "一度も見えない関節があります")
    path = write_view(ws)
    assert index(path)["pitches"][1]["runs"] == {"fake x1": "failed"}
    assert pitch(path, "pitch-0002")["runs"]["fake x1"]["message"] == "一度も見えない関節があります"
    infer_pitch(ws, "pitch-0002", FakeLifter())
    assert index(write_view(ws))["pitches"][1]["runs"] == {"fake x1": "ok"}


def test_壊れた結果は失敗として扱いページは作る(ws):
    result = infer_pitch(ws, "pitch-0001", FakeLifter())
    result.path.write_text('{"schema_version": "pose3d/0.1"', encoding="utf-8")
    assert index(write_view(ws))["pitches"][0]["runs"] == {"fake x1": "failed"}


def test_1球の中身はコマの番号とリリースと欠損を持つ(ws):
    infer_pitch(ws, "pitch-0001", FakeLifter())
    got = pitch(write_view(ws), "pitch-0001")
    assert (got["first"], got["count"], got["fps"]) == (600, 7, 30.0)
    assert (got["release"], got["releaseBy"]) == (604, "人が修正") and got["hand"] in ("left", "right")
    assert got["video"] == "../pitches/pitch-0001/clip.mp4"
    assert got["pose2d"][3][10] is None and got["pose2d"][0][10] == [122, 110]
    run = got["runs"]["fake x1"]
    assert run["joints"][3][16] is None and len(run["joints"][0][16]) == 3
    assert run["state"][3][16] == "2" and run["state"][0] == "0" * 17
    assert run["fpsInference"] == 30.0
    assert got["extent"] == 164


def test_メモと動画の場所は載せない(ws):
    infer_pitch(ws, "pitch-0001", FakeLifter())
    path = write_view(ws)
    text = path.read_text(encoding="utf-8") + "".join(p.read_text(encoding="utf-8") for p in (path.parent / "pose3d-view").iterdir())
    assert "秘密" not in text and "secret" not in text
    assert index(path)["pitches"][0]["label"] == "スライダー・ボール"


def test_人の入力を書き換えない(ws):
    before = inputs_path(ws).read_bytes()
    write_view(ws)
    assert inputs_path(ws).read_bytes() == before
