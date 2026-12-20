import json

import cv2
import numpy as np
import pytest

from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.release_label import _spread, main
from cap_game_analysis.workspace import Workspace, write_json
from helpers import person, read_image
from test_keyframes import RELEASE, throw

START = 1000


def shade(k):
    """圧縮で色が少し変わっても、隣のコマと区別できる明るさ。"""
    return min(max((k - 20) * 7, 0), 250)


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path / "ws")
    write_json(w.root / "config.used.json", {"game_id": "g", "roles": {
        "pitcher_roi": [0.0, 0.5, 0.4, 0.5], "batter_roi": [0.6, 0.4, 0.3, 0.2]}})
    write_json(w.detection / "pitch-events.json", {"video_id": "v1", "events": [
        {"pitch_id": "pitch-0001", "start_frame": START, "end_frame": START + 70, "is_pitch": True},
        {"pitch_id": "pitch-0002", "start_frame": 2000, "end_frame": 2070, "is_pitch": False}]})
    samples = tuple(PoseSample(START + i, i / 30, 1, person(wrist=throw(i))) for i in range(70))
    write_json(w.pitch_dir("pitch-0001") / "pitcher.pose.json",
               to_pose_json(PoseTrack("pitcher", samples), "pitch-0001", 30, "v", {}))
    out = cv2.VideoWriter(str(w.pitch_dir("pitch-0001") / "overlay.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 240))
    for i in range(70):
        out.write(np.full((240, 320, 3), shade(i), np.uint8))
    out.release()
    return w


def test_ページのコマの番号は元の動画のフレームと一致する(ws):
    assert main(["--out", str(ws.root)]) == 0
    page = (ws.reports / "release.html").read_text(encoding="utf-8")
    assert page.count('class="row"') == 1 and "pitch-0002" not in page
    for k in (RELEASE - 14, RELEASE, RELEASE + 10):
        tile = read_image(ws.reports / "release-tiles" / "pitch-0001" / f"{START + k}.jpg")
        assert abs(float(tile.mean()) - shade(k)) <= 3
    assert f'data-frame="{START + RELEASE + 11}"' not in page


def test_ずれを符号付きで出し分からない球は数えない(ws):
    ws.reports.mkdir(parents=True, exist_ok=True)
    (ws.reports / "release-truth.csv").write_text(
        f"pitch_id,release_frame\npitch-0001,{START + RELEASE - 1}\npitch-0002,none\n", encoding="utf-8")
    assert main(["--out", str(ws.root), "--evaluate"]) == 0
    result = json.loads((ws.reports / "release-evaluation.json").read_text(encoding="utf-8"))
    assert (result["labelled"], result["median_signed_error"], result["within_1"]) == (1, 1, 1.0)


@pytest.mark.parametrize("text", [None, "pitch_id,release_frame\npitch-0099,5\n", "pitch_id,release_frame\npitch-0001,x\n"])
def test_正解の誤りは終了コード2(ws, text):
    if text:
        ws.reports.mkdir(parents=True, exist_ok=True)
        (ws.reports / "release-truth.csv").write_text(text, encoding="utf-8")
    assert main(["--out", str(ws.root), "--evaluate"]) == 2


def test_解析していないフォルダは終了コード2(tmp_path):
    assert main(["--out", str(tmp_path)]) == 2


def test_球は全体から均等に選ぶ():
    assert _spread([str(i) for i in range(10)], 5) == ["0", "2", "4", "6", "8"]
