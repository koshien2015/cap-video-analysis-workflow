import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from cap_game_analysis import dashboard
from cap_game_analysis.catch import CATCH_FILE
from cap_game_analysis.engine import games, main, pitches
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.inputs import VERSION
from cap_game_analysis.workspace import read_json, write_json
from test_course import MARKS
from test_pitcher_report import _game

SAMPLES = Path(__file__).parent.parent / "app" / "shared" / "samples"
PITCHERS = [{"name": "投手", "from_pitch": "pitch-0001"}]


def _sample(name, found):
    """UPDATE_SAMPLES=1 なら、今の結果を見本にする。"""
    if os.environ.get("UPDATE_SAMPLES"):
        (SAMPLES / name).write_text(json.dumps(found, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return read_json(SAMPLES / name)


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
    out = json.loads(capsys.readouterr().out)
    assert out == _sample("games.json", out)


def test_入力の画面に要るものを見本と同じ形で出す(tmp_path, capsys):
    ws = _analyzed(tmp_path, "g1", pitchers=[])
    (ws.pitch_dir("pitch-0003") / "pitcher.pose.json").unlink()
    write_json(ws.reports / CATCH_FILE, {"version": "x", "frames": {"pitch-0002": 58}})
    assert main(["pitches", "--game", "g1", "--workspace", str(tmp_path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out == _sample("pitches.json", out)
    assert [p["caught"] for p in out["pitches"]] == [None, 58, None]
    assert out["distanceM"] == 9.22
    assert [o["key"] for o in out["outcomes"] if not o["reaches"]] == ["foul", "in_play_out", "in_play_hit", "hit_by_pitch"]
    assert [p["release"] is None for p in out["pitches"]] == [False, False, True]
    assert not any("is_pitch" in p or "swung" in p for p in out["pitches"])
    assert (tmp_path / "inputs.sqlite").is_file()


def test_アプリが直接読み書きする表を見本と同じ形で作る(tmp_path):
    """アプリの試験は、この見本の表に書く。"""
    _analyzed(tmp_path, "g1")
    pitches(tmp_path, "g1")
    with closing(sqlite3.connect(tmp_path / "inputs.sqlite")) as db:
        tables = [sql for (sql,) in db.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY name")]
    text = ";\n".join([*tables, f"PRAGMA user_version = {VERSION}"]) + ";\n"
    if os.environ.get("UPDATE_SAMPLES"):
        (SAMPLES / "inputs.sql").write_text(text, encoding="utf-8", newline="\n")
    assert text == (SAMPLES / "inputs.sql").read_text(encoding="utf-8")


def test_無い試合の入力は断る(tmp_path, capsys):
    _analyzed(tmp_path, "g1")
    for name in ("g9", "..", "../games/g1", ""):
        with pytest.raises(TruthError, match="試合がありません"):
            pitches(tmp_path, name)
    assert main(["pitches", "--game", "g9", "--workspace", str(tmp_path)]) == 2
    assert "g9" in capsys.readouterr().err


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
