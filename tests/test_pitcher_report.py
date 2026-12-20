import json
import sqlite3

import numpy as np
import pytest

from cap_game_analysis.config import ConfigError, parse_config
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.form import FORM_VERSION, METRICS
from cap_game_analysis.form_report import build_rows
from cap_game_analysis.pitcher_report import main
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.series import SERIES_VERSION, STEPS, measure_series
from cap_game_analysis.store import build_database
from cap_game_analysis.workspace import Workspace, write_json
from helpers import person
from test_keyframes import RELEASE, throw

ROLES = {"pitcher_roi": [0.0, 0.5, 0.4, 0.5], "batter_roi": [0.6, 0.4, 0.3, 0.2]}


def _track(glove=0.0, seed=0):
    rng, samples = np.random.default_rng(seed), []
    for i in range(70):
        p = person(wrist=throw(i))
        p.keypoints[9] += [0, -glove * (i >= RELEASE - 15) + rng.normal()]  # 左手首
        samples.append(PoseSample(i, i / 30, 1, p))
    return PoseTrack("pitcher", tuple(samples))


def _game(root, name, pitchers, count=14):
    """奇数番目がフォークで、リリースの0.5秒前から左手を上げる。"""
    ws = Workspace(root / "games" / name)
    write_json(ws.root / "config.json", {"roles": ROLES, "pitchers": pitchers, "game": {"played_on": "2026-12-20"}})
    ids = [f"pitch-{i + 1:04d}" for i in range(count)]
    write_json(ws.detection / "pitch-events.json", {"video_id": name, "fps": 30, "events": [
        {"pitch_id": p, "start_sec": 0.0, "start_frame": 0, "end_frame": 70, "is_pitch": True} for p in ids]})
    for i, p in enumerate(ids):
        write_json(ws.pitch_dir(p) / "pitcher.pose.json", to_pose_json(_track(60 if i % 2 else 0, i), p, 30, "v", {}))
    ws.reports.mkdir(parents=True)
    lines = [f"{p},{'no_batter' if i == 0 else 'ball'},{4 if i % 2 else 0}," for i, p in enumerate(ids)]
    (ws.reports / "pitch-results.csv").write_text("\n".join(["pitch_id,outcome,pitch_type,memo", *lines]), encoding="utf-8")
    return ws


def _data(path):
    return json.loads(path.read_text(encoding="utf-8").split('id="data">')[1].split("</script>")[0])


def test_姿勢の系列はリリースを終わりにしてそろえる():
    s = measure_series(_track(60), RELEASE, "right", 30)
    assert all(len(v) == len(STEPS) for v in s.values())
    assert s["glove_height"][-1] - s["glove_height"][-31] == pytest.approx(1.0, abs=0.1)
    assert np.isnan(s["lean"][0])  # 区間が始まる前
    assert np.nanmax(np.abs(s["lean"])) < 0.01
    assert measure_series(_track(), None, "right", 30) == {}


def test_同じ人を試合をまたいでまとめ球種の差が出る時点を答える(tmp_path, capsys):
    for name in ("g1", "g2"):
        _game(tmp_path, name, [{"name": "山田", "from_pitch": "pitch-0001", "person": "yamada"}])
    _game(tmp_path, "g3", [])
    assert main(["--workspace", str(tmp_path)]) == 0
    assert "g3" in capsys.readouterr().out
    db = sqlite3.connect(tmp_path / "cap.sqlite")
    assert db.execute("SELECT pitcher_id, count(*) FROM pitches GROUP BY 1").fetchall() == [("yamada", 28)]
    db.close()
    data = _data(tmp_path / "pitchers" / "yamada.html")
    assert len(data["pitches"]) == 26  # 投球練習は除く
    pair = data["q1"]["pairs"][0]
    start = {s["label"]: s["start"] for s in pair["series"]}
    assert start["投げない手の高さ"] == pytest.approx(0.47, abs=0.07)
    assert start["投げる手の高さ"] is None and start["体の傾き"] is None


def test_名前が同じでも同じ人と書かなければ分ける(tmp_path):
    for name in ("g1", "g2"):
        _game(tmp_path, name, [{"name": "1番", "from_pitch": "pitch-0001"}], count=2)
    assert main(["--workspace", str(tmp_path)]) == 0
    assert sorted(p.name for p in (tmp_path / "pitchers").iterdir()) == ["g1_1番.html", "g2_1番.html"]


def test_骨格を差し替えると一覧とSQLiteが同じ値に更新される(tmp_path):
    ws = _game(tmp_path, "g1", [{"name": "A", "from_pitch": "pitch-0001"}], count=1)
    path = tmp_path / "cap.sqlite"

    def recalculate():
        build_database(tmp_path / "games", path)
        row = build_rows(ws)[0]
        db = sqlite3.connect(path)
        try:
            values = {k: (v, version) for k, v, version in db.execute(
                "SELECT metric, value, version FROM metrics WHERE at_sec IS NULL")}
        finally:
            db.close()
        for key, _, _ in METRICS:
            assert values[key] == (row[key], FORM_VERSION)
        assert values["glove_peak"][1] == SERIES_VERSION
        return values["glove_peak"][0]

    before = recalculate()
    write_json(ws.pitch_dir("pitch-0001") / "pitcher.pose.json", to_pose_json(_track(60), "pitch-0001", 30, "v", {}))
    assert recalculate() > before


def test_失敗したら前のSQLiteを残す(tmp_path):
    ws = _game(tmp_path, "g1", [{"name": "A", "from_pitch": "pitch-0001"}], count=2)
    path = tmp_path / "cap.sqlite"
    build_database(tmp_path / "games", path)
    before = path.read_bytes()
    (ws.reports / "pitch-results.csv").write_text("pitch_id,outcome,pitch_type,memo\npitch-0001,xx,,\n", encoding="utf-8")
    with pytest.raises(TruthError, match="g1"):
        build_database(tmp_path / "games", path)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".cap.sqlite.*"))


def test_試合の設定が違えば知らせる(tmp_path, capsys):
    assert main(["--workspace", str(tmp_path)]) == 2
    assert "解析した試合がありません" in capsys.readouterr().err
    for bad in ({"game": {"played_on": "12/20"}}, {"pitchers": [{"name": "A", "from_pitch": "pitch-0001", "x": 1}]}):
        with pytest.raises(ConfigError):
            parse_config(bad)
