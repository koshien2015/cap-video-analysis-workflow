import csv
import json

import numpy as np
import pytest

from cap_game_analysis.backends import KEYPOINT_NAMES
from cap_game_analysis.config import ConfigError, PitcherSpan, parse_config
from cap_game_analysis.form import measure_form
from cap_game_analysis.form_report import main, pitcher_of
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.workspace import Workspace, write_json
from helpers import person
from test_keyframes import RELEASE, throw

# 胴長は60px、腰の高さは y=120


def track(dy=lambda i: 0, count=70, start=0, hide=()):
    samples = []
    for i in range(start, count):
        p = person(dy=dy(i), wrist=(140, 60 + dy(i)))
        if i in hide:
            p.scores[KEYPOINT_NAMES.index("left_ear")] = 0.1
        samples.append(PoseSample(i, i / 30, 1, p))
    return PoseTrack("pitcher", tuple(samples))


def test_リリース前の1秒の動きを胴長の単位で出す():
    # リリースまでの30フレームで30px沈み、リリースの後は大きく動く
    form = measure_form(track(lambda i: min(max(i - 10, 0), 30) + (200 if i > RELEASE else 0)), RELEASE, "right")
    assert form.wrist_height == pytest.approx(1.0, abs=0.01)
    assert form.hip_drop == pytest.approx(0.5, abs=0.01)
    assert form.head_range_y == pytest.approx(0.5, abs=0.01)
    assert form.head_range_x == pytest.approx(0.0, abs=0.01)
    assert not form.needs_review


def test_短い欠けは補い多く欠けたら要確認にする():
    assert not measure_form(track(hide=(20, 21)), RELEASE, "right").needs_review
    form = measure_form(track(hide=range(15, 30)), RELEASE, "right")
    assert form.needs_review and "観測率" in form.reason


@pytest.mark.parametrize("value,release,hand", [(None, 40, "right"), (track(), None, None), (track(start=20), 40, "right")])
def test_材料が足りなければ理由を付けて空にする(value, release, hand):
    form = measure_form(value, release, hand)
    assert form.wrist_height is None and form.reason


def test_投手は交代した区間で分ける():
    spans = parse_config({"pitchers": [{"name": "B", "from_pitch": "pitch-0005"}, {"name": "A", "from_pitch": "pitch-0001"}]}).pitchers
    assert spans[0] == PitcherSpan("A", "pitch-0001")
    assert [pitcher_of(p, spans) for p in ("pitch-0004", "pitch-0005")] == ["A", "B"]
    assert pitcher_of("pitch-0001", ()) == "投手"
    with pytest.raises(ConfigError, match="pitchers"):
        parse_config({"pitchers": [{"name": "A"}]})


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path / "ws")
    write_json(w.root / "config.json", {"roles": {"pitcher_roi": [0.0, 0.5, 0.4, 0.5], "batter_roi": [0.6, 0.4, 0.3, 0.2]}})
    write_json(w.detection / "pitch-events.json", {"video_id": "v", "fps": 30, "events": [
        {"pitch_id": "pitch-0001", "start_sec": 0.0, "start_frame": 0, "end_frame": 70, "is_pitch": True}]})
    t = PoseTrack("pitcher", tuple(PoseSample(i, i / 30, 1, person(wrist=throw(i))) for i in range(70)))
    write_json(w.pitch_dir("pitch-0001") / "pitcher.pose.json", to_pose_json(t, "pitch-0001", 30, "v", {}))
    w.reports.mkdir(parents=True)
    return w


def test_球種と結果を並べた一覧を作る(ws):
    (ws.reports / "pitch-results.csv").write_text(
        "pitch_id,outcome,pitch_type,memo\npitch-0001,ball,2,\"</script>\"\n", encoding="utf-8")
    assert main(["--out", str(ws.root)]) == 0
    with (ws.reports / "form.csv").open(encoding="utf-8-sig") as f:
        row = next(csv.DictReader(f))
    assert (row["pitch_type"], row["outcome"], row["release_frame"]) == ("スライダー", "ボール", str(RELEASE))
    page = (ws.reports / "form.html").read_text(encoding="utf-8")
    data = json.loads(page.split('id="data">')[1].split("</script>")[0])
    assert data["rows"][0]["memo"] == "</script>" and data["rows"][0]["group"] == "ball"


def test_結果が無くても作れ球種の誤りは終了コード2(ws):
    assert main(["--out", str(ws.root)]) == 0
    (ws.reports / "pitch-results.csv").write_text("pitch_id,outcome,pitch_type,memo\npitch-0001,ball,99,\n", encoding="utf-8")
    assert main(["--out", str(ws.root)]) == 2


def test_平滑化は窓ごとに2次式を当てはめた値と一致する():
    from cap_game_analysis.form import _smooth
    rng = np.random.default_rng(0)
    for count in (2, 3, 6, 9, 31):
        values = rng.normal(size=count) * 100 + 900
        window = min(9, count) - (min(9, count) % 2 == 0)
        expected = values if window < 3 else [
            np.polyval(np.polyfit(np.arange(window), values[a:a + window], 2), i - a)
            for i in range(count) for a in [min(max(i - window // 2, 0), count - window)]]
        assert _smooth(values) == pytest.approx(expected, abs=1e-8)
