import json
from dataclasses import replace

import pytest

from cap_game_analysis.evaluate import TruthError, evaluate, read_truth, write_evaluation
from cap_game_analysis.labeling import write_labeling_page
from cap_game_analysis.workspace import Workspace, write_json


def event(pid, is_pitch, release=None):
    return {"pitch_id": pid, "start_frame": 0, "end_frame": 30, "start_sec": 0.0, "end_sec": 1.0, "onset_frame": 5,
            "is_pitch": is_pitch, "confidence": 0.9, "needs_review": False, "reasons": [],
            "evidence": {"peak_wrist_speed": 8.0, "release_frame_candidate": release}}


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path / "ws")
    write_json(w.detection / "pitch-events.json", {"video_id": "v1", "fps": 30, "events": [
        event("pitch-0001", True, 10), event("pitch-0002", True, 20), event("pitch-0003", False),
        event("pitch-0004", False), event("pitch-0005", True, 7),
    ]})
    return w


def write_truth(w, text):
    path = w.reports / "truth.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("﻿" + text, encoding="utf-8")
    return path


def test_適合率と再現率と検出の取りこぼしとリリースのずれを出す(ws):
    write_truth(ws, "pitch_id,truth_is_pitch,truth_release_frame,memo\n"
                    "pitch-0001,1,12,\npitch-0002,0,,\npitch-0003,1,,\"牽制, かも\"\npitch-0004,0,,\n"
                    "pitch-0005,,,\nmissed,2,,\n")
    result = evaluate(ws, read_truth(ws.reports / "truth.csv"))
    assert (result.true_positive, result.false_positive, result.false_negative, result.true_negative) == (1, 1, 1, 1)
    assert result.precision == 0.5 and result.recall_of_verify == 0.5 and result.f1 == 0.5
    assert result.recall_of_detection == 0.5 and result.recall_end_to_end == 0.25
    assert result.unsure == 1
    assert result.release_error_frames == {"count": 1, "median": 2, "max": 2, "within_2": 1.0, "within_5": 1.0}
    path = write_evaluation(ws, read_truth(ws.reports / "truth.csv"))
    assert json.loads(path.read_text(encoding="utf-8"))["labelled"] == 4
    unknown = evaluate(ws, replace(read_truth(ws.reports / "truth.csv"), missed=None))
    assert unknown.recall_of_detection is None and unknown.recall_end_to_end is None and unknown.precision == 0.5


def test_正解が無いときと別の実行の正解はわかるエラー(ws):
    with pytest.raises(TruthError, match="ありません"):
        read_truth(ws.reports / "truth.csv")
    write_truth(ws, "pitch_id,truth_is_pitch,truth_release_frame,memo\npitch-0099,1,,\n")
    with pytest.raises(TruthError, match="候補に無い"):
        evaluate(ws, read_truth(ws.reports / "truth.csv"))


def test_正解付けのページに全区間と判定が並ぶ(ws):
    page = write_labeling_page(ws).read_text(encoding="utf-8")
    assert page.count('class="row"') == 5
    assert "../pitches/pitch-0003/sheet.jpg" in page
    assert '"truth:" + "v1"' in page
