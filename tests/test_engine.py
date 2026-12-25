import json
import os
from pathlib import Path

from cap_game_analysis import dashboard
from cap_game_analysis.engine import games, main
from cap_game_analysis.workspace import read_json, write_json
from test_course import MARKS
from test_pitcher_report import _game

SAMPLE = Path(__file__).parent.parent / "app" / "shared" / "samples" / "games.json"
PITCHERS = [{"name": "投手", "from_pitch": "pitch-0001"}]


def _csv(ws, name, lines):
    (ws.reports / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def _analyzed(root, name, pitchers=PITCHERS, count=3):
    ws = _game(root, name, pitchers, count)
    write_json(ws.reports / "summary.json", {})
    return ws


def _confirm(ws, count):
    _csv(ws, "truth.csv", ["pitch_id,truth_is_pitch,memo", *(f"pitch-{i:04d},1," for i in range(1, count + 1))])


def _step(root, name="g1"):
    return next(g for g in games(root)["games"] if g["id"] == name)["next"]


def test_次にすることは手順の順に進む(tmp_path):
    ws = _game(tmp_path, "g1", [], 3)
    assert _step(tmp_path) == "analyze"
    write_json(ws.reports / "summary.json", {})
    _csv(ws, "pitch-results.csv", ["pitch_id,outcome,pitch_type,memo", "pitch-0001,no_batter,,"])
    assert _step(tmp_path) == "confirm"
    _confirm(ws, 3)
    assert _step(tmp_path) == "pitchers"
    config = read_json(ws.root / "config.json")
    write_json(ws.root / "config.json", {**config, "pitchers": PITCHERS})
    assert _step(tmp_path) == "results"
    _csv(ws, "pitch-results.csv", ["pitch_id,outcome,pitch_type,memo", "pitch-0001,no_batter,,", "pitch-0002,ball,,", "pitch-0003,ball,,"])
    assert _step(tmp_path) == "marks"
    write_json(ws.root / "config.json", {**config, "pitchers": PITCHERS, "marks": {"rubber": MARKS.rubber, "plate": MARKS.plate}})
    assert _step(tmp_path) == "cap"
    _csv(ws, "cap-points.csv", ["pitch_id,frame_index,x,y", "pitch-0002,40,1,1"])
    (status,) = games(tmp_path)["games"]
    assert status["next"] is None
    assert (status["pitches"], status["targets"], status["caps"]) == (3, 2, 1)


def test_アプリと取り決めたJSONの見本と同じ形で出す(tmp_path, capsys):
    ws = _analyzed(tmp_path, "g1")
    _confirm(ws, 3)
    _game(tmp_path, "g2", [], 3)
    broken = _analyzed(tmp_path, "g3")
    write_json(broken.root / "config.json", {"知らない項目": 1})
    assert main(["games", "--workspace", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(SAMPLE.read_text(encoding="utf-8"))


def test_試合が無ければ空の一覧を返す(tmp_path):
    assert games(tmp_path)["games"] == [] and games(tmp_path)["dashboard"] == {"exists": False, "stale": False}


def test_もとになるものが変わったときだけ分析画面を古いとする(tmp_path):
    ws = _analyzed(tmp_path, "g1")
    dashboard.write_dashboard(tmp_path)
    assert games(tmp_path)["dashboard"] == {"exists": True, "stale": False}
    _confirm(ws, 3)
    assert games(tmp_path)["dashboard"]["stale"]
    dashboard.write_dashboard(tmp_path)
    assert not dashboard.is_stale(tmp_path)
    config = ws.root / "config.json"
    os.utime(config, ns=(1, 1))
    assert dashboard.is_stale(tmp_path)


def test_作り直しに失敗しても前の分析画面を残す(tmp_path):
    ws = _analyzed(tmp_path, "g1")
    path, _ = dashboard.write_dashboard(tmp_path)
    before = path.read_bytes()
    _csv(ws, "pitch-results.csv", ["pitch_id,outcome,pitch_type,memo", "pitch-0001,知らない,,"])
    assert dashboard.main(["--workspace", str(tmp_path)]) == 2
    assert path.read_bytes() == before and dashboard.is_stale(tmp_path)
