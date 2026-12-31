import json

import pytest

from cap_game_analysis.backends import KEYPOINT_NAMES
from cap_game_analysis.pitch_label import main
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.swing import judge_swing
from cap_game_analysis.workspace import Workspace, write_json
from helpers import person
from test_keyframes import RELEASE, throw


def batter(move=0.0, at=RELEASE + 12, count=80, crouch=False, track_id=lambda i: 1):
    """at から5フレームかけて、両手を move（胴長 S）だけ動かす。"""
    samples = []
    for i in range(count):
        p = person()
        for name in ("left_wrist", "right_wrist"):
            p.keypoints[KEYPOINT_NAMES.index(name)] += [60 * move * min(max(i - at, 0), 5) / 5, 0]
        if crouch:
            for name in ("left_ankle", "right_ankle"):
                p.keypoints[KEYPOINT_NAMES.index(name)][1] = 145
        samples.append(PoseSample(i, i / 30, track_id(i), p))
    return PoseTrack("batter", tuple(samples))


def test_振った球と見送った球を分ける():
    swing = judge_swing(batter(1.5), RELEASE)
    assert (swing.batter_present, swing.swung, swing.needs_review) == (True, True, False)
    assert swing.hand_move == pytest.approx(1.5, abs=0.05)
    take = judge_swing(batter(0.2), RELEASE)
    assert (take.swung, take.needs_review) == (False, False)


def test_しきい値の近くは要確認にする():
    assert judge_swing(batter(1.15), RELEASE).needs_review


def test_リリースより前の動きは数えない():
    assert judge_swing(batter(1.5, at=RELEASE - 8), RELEASE).swung is False


def test_しゃがんだ捕手だけなら打者なしにする():
    r = judge_swing(batter(1.5, crouch=True), RELEASE)
    assert (r.batter_present, r.swung) == (False, None)


@pytest.mark.parametrize("track,release", [
    (None, RELEASE), (batter(1.5), None), (batter(1.5, count=20), 100), (batter(1.5, track_id=lambda i: i // 5), RELEASE),
])
def test_材料が足りなければ判定しない(track, release):
    r = judge_swing(track, release)
    assert r.swung is None and r.needs_review and r.reason


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path / "ws")
    write_json(w.root / "config.used.json", {"game_id": "g", "roles": {
        "pitcher_roi": [0.0, 0.5, 0.4, 0.5], "batter_roi": [0.6, 0.4, 0.3, 0.2]}})
    ids = ["pitch-0001", "pitch-0002", "pitch-0003"]
    write_json(w.detection / "pitch-events.json", {"video_id": "v1", "fps": 30, "events": [
        {"pitch_id": pid, "start_frame": 0, "end_frame": 80, "is_pitch": True} for pid in ids]})
    write_json(w.reports / "summary.json", {"video": {"width": 200, "height": 400}})
    pitcher = PoseTrack("pitcher", tuple(PoseSample(i, i / 30, 1, person(wrist=throw(i))) for i in range(80)))
    for pid, track in zip(ids, (batter(1.5), batter(1.5), batter(crouch=True))):
        for role, t in (("pitcher", pitcher), ("batter", track)):
            write_json(w.pitch_dir(pid) / f"{role}.pose.json", to_pose_json(t, pid, 30, "v", {}))
    return w


def test_ページはリリースの少し前から再生し打者を中心に拡大する(ws):
    assert main(["--out", str(ws.root)]) == 0
    page = (ws.reports / "pitches.html").read_text(encoding="utf-8")
    assert json.dumps({"id": "pitch-0001", "clip": "clip.mp4", "start": round(RELEASE / 30 - 0.7, 3), "x": 50.0, "y": 29.4}) in page
    assert '<option value="8">ライズ</option>' in page


@pytest.mark.parametrize("size, tall", [((200, 400), True), ((400, 200), False)])
def test_縦の映像は画面の高さに収める(ws, size, tall):
    write_json(ws.reports / "summary.json", {"video": {"width": size[0], "height": size[1]}})
    assert main(["--out", str(ws.root)]) == 0
    assert ('<video class="tall"' in (ws.reports / "pitches.html").read_text(encoding="utf-8")) is tall


def test_スイングと打者の有無の正解数を出す(ws):
    (ws.reports / "pitch-results.csv").write_text(
        "pitch_id,outcome,pitch_type,memo\npitch-0001,foul,0,\npitch-0002,ball,,\npitch-0003,no_batter,,\n", encoding="utf-8")
    assert main(["--out", str(ws.root), "--evaluate"]) == 0
    r = json.loads((ws.reports / "swing-evaluation.json").read_text(encoding="utf-8"))
    assert (r["labelled"], r["correct"], r["false_swings"]) == (2, 1, ["pitch-0002"])
    assert r["batter_present"] == {"labelled": 3, "correct": 3}


@pytest.mark.parametrize("text", [None, "pitch-0001,homerun,,", "pitch-0099,foul,,"])
def test_結果の誤りは終了コード2(ws, text):
    if text:
        (ws.reports / "pitch-results.csv").write_text(f"pitch_id,outcome,pitch_type,memo\n{text}\n", encoding="utf-8")
    assert main(["--out", str(ws.root), "--evaluate"]) == 2
