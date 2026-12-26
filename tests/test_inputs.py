import sqlite3
from contextlib import closing

import pytest

from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.inputs import Result, all_points, export_inputs, inputs_path, load_inputs, main, prepare_inputs, true_pitch_ids, truth_of
from cap_game_analysis.workspace import Workspace

TRUTH = "pitch_id,truth_is_pitch,truth_release_frame,memo\npitch-0001,1,,\npitch-0002,0,,素振り\npitch-0003,,,\nmissed,2,,\n"
RESULTS = "pitch_id,outcome,pitch_type,memo\npitch-0001,ball,5,低い\npitch-0003,,,\n"
POINTS = "pitch_id,frame_index,x,y,bounced\npitch-0001,10,1.5,2,\npitch-0001,11,3,4,1\npitch-0001,12,5,6,\n"
EVENTS = [{"pitch_id": f"pitch-000{i}", "is_pitch": True, "start_frame": 0, "end_frame": 99} for i in (1, 2, 3)]


def _put(ws, name, text):
    ws.reports.mkdir(parents=True, exist_ok=True)
    (ws.reports / name).write_text(text, encoding="utf-8-sig")


def _edit(ws, sql):
    with closing(sqlite3.connect(inputs_path(ws))) as db, db:
        db.execute(sql)


@pytest.fixture
def game(tmp_path):
    ws = Workspace(tmp_path / "games" / "g1")
    for name, text in (("truth.csv", TRUTH), ("pitch-results.csv", RESULTS), ("cap-points.csv", POINTS),
                       ("release-fixes.csv", "pitch_id,release_frame\npitch-0001,7\n"), ("pitch-speeds.csv", "pitch_id,kmh\npitch-0001,78.5\npitch-0003,\n")):
        _put(ws, name, text)
    return ws


def test_入力のCSVをSQLiteに取り込んで読む(game, tmp_path):
    found = load_inputs(game)
    assert inputs_path(game) == tmp_path / "inputs.sqlite" and inputs_path(game).is_file()
    assert found.truth == {"pitch-0001": True, "pitch-0002": False, "pitch-0003": None}
    assert found.results == {"pitch-0001": Result("ball", 5, "低い"), "pitch-0003": Result("", None, "")}
    assert found.release_fixes == {"pitch-0001": 7}
    assert found.points == {"pitch-0001": {10: (1.5, 2), 11: (3, 4), 12: (5, 6)}}
    assert found.bounces == {"pitch-0001": 11}
    assert found.speeds == {"pitch-0001": 78.5}
    assert true_pitch_ids(game, EVENTS) == ["pitch-0001"]


def test_入力が無い試合ではSQLiteを作らず判定が投球の区間を使う(tmp_path):
    ws = Workspace(tmp_path / "games" / "g1")
    assert load_inputs(ws).truth is None
    assert len(true_pitch_ids(ws, EVENTS)) == 3
    assert not inputs_path(ws).exists()


def test_CSVを消しても入力は残る(game):
    before = load_inputs(game)
    for path in game.reports.glob("*.csv"):
        path.unlink()
    assert load_inputs(game) == before


def test_CSVを書き直すと行が減っても取り込み直す(game):
    load_inputs(game)
    _put(game, "cap-points.csv", "pitch_id,frame_index,x,y\npitch-0001,10,9,9\n")
    assert load_inputs(game).points == {"pitch-0001": {10: (9, 9)}}
    assert load_inputs(game).bounces == {}


def test_SQLiteの直しは変わっていないCSVで上書きしない(game):
    load_inputs(game)
    _edit(game, "UPDATE pitch_results SET outcome = 'foul' WHERE pitch_id = 'pitch-0001'")
    assert load_inputs(game).results["pitch-0001"].outcome == "foul"


def test_両方が直されていたら何も変えずに止め選んだほうを使える(game, tmp_path, capsys):
    load_inputs(game)
    _edit(game, "UPDATE pitch_results SET outcome = 'foul' WHERE pitch_id = 'pitch-0001'")
    _put(game, "pitch-results.csv", RESULTS.replace("ball", "called_strike"))
    _put(game, "release-fixes.csv", "pitch_id,release_frame\npitch-0001,8\n")
    with pytest.raises(TruthError, match="両方が直されています"):
        load_inputs(game)
    with closing(sqlite3.connect(inputs_path(game))) as db:
        assert db.execute("SELECT outcome FROM pitch_results WHERE pitch_id = 'pitch-0001'").fetchone() == ("foul",)
        assert db.execute("SELECT release_frame FROM release_fixes").fetchall() == [(7,)]
    assert main(["--workspace", str(tmp_path)]) == 2
    assert main(["--workspace", str(tmp_path), "--take-csv", "g1"]) == 0
    assert load_inputs(game).results["pitch-0001"].outcome == "called_strike"
    assert "結果 1" in capsys.readouterr().out


@pytest.mark.parametrize("name, text", [
    ("pitch-results.csv", "pitch_id,outcome,pitch_type,memo\npitch-0001,home_run,,\n"),
    ("pitch-results.csv", "pitch_id,outcome,pitch_type,memo\npitch-0001,ball,99,\n"),
    ("cap-points.csv", "pitch_id,frame_index,x,y\npitch-0001,10,a,1\n"),
    ("pitch-speeds.csv", "pitch_id,kmh\npitch-0001,800\n"),
    ("pitch-speeds.csv", "pitch_id,kmh\npitch-0001,速い\n"),
])
def test_読めないCSVなら前の入力を残して止める(game, name, text):
    before = load_inputs(game)
    good = (game.reports / name).read_text(encoding="utf-8-sig")
    _put(game, name, text)
    with pytest.raises(TruthError):
        load_inputs(game)
    _put(game, name, good)
    assert load_inputs(game) == before


def test_書き出したCSVを別の場所で取り込むと同じ入力になる(game, tmp_path):
    before = load_inputs(game)
    export_inputs(game, tmp_path / "out")
    copy = Workspace(tmp_path / "other" / "games" / "g1")
    for path in (tmp_path / "out" / "g1").iterdir():
        _put(copy, path.name, path.read_text(encoding="utf-8-sig"))
    assert load_inputs(copy) == before


def test_試合ごとに分けて持ちgamesの外の試合は混ぜない(game, tmp_path):
    other, outside = Workspace(tmp_path / "games" / "g2"), Workspace(tmp_path / "holdout" / "g1")
    _put(other, "release-fixes.csv", "pitch_id,release_frame\npitch-0001,99\n")
    assert load_inputs(other).release_fixes == {"pitch-0001": 99}
    assert load_inputs(game).release_fixes == {"pitch-0001": 7}
    assert inputs_path(outside) == outside.root / "inputs.sqlite"


def test_新しい版で作られたSQLiteには触らない(game):
    load_inputs(game)
    _edit(game, "PRAGMA user_version = 99")
    with pytest.raises(TruthError, match="新しい版"):
        load_inputs(game)


def test_読み取った位置が無い球はモデルの位置を使う(game):
    (game.reports / "cap-auto.csv").write_text("pitch_id,frame_index,x,y\npitch-0001,10,0,0\npitch-0002,20,1,1\n", encoding="utf-8")
    found = all_points(game)
    assert found["pitch-0001"][10] == (1.5, 2) and found["pitch-0002"] == {20: (1, 1)}


def test_結果のCSVを取り込み直しても球速は消えない(game):
    load_inputs(game)
    (game.reports / "pitch-speeds.csv").unlink()
    _edit(game, "INSERT INTO pitch_speeds VALUES ('g1', 'pitch-0003', 80)")
    _put(game, "pitch-results.csv", "pitch_id,outcome,pitch_type,memo\npitch-0001,foul,,\n")
    assert load_inputs(game).results == {"pitch-0001": Result("foul", None, "")}
    assert load_inputs(game).speeds == {"pitch-0001": 78.5, "pitch-0003": 80}


def test_前の版のSQLiteは控えを残して球速の表を足す(game):
    load_inputs(game)
    _edit(game, "DROP TABLE pitch_speeds")
    _edit(game, "DROP TABLE videos")
    _edit(game, "DROP TABLE at_bat_fixes")
    _edit(game, "DROP TABLE match_videos")
    _edit(game, "DROP TABLE matches")
    _edit(game, "DROP TABLE catch_fixes")
    _edit(game, "PRAGMA user_version = 2")
    (game.reports / "pitch-speeds.csv").unlink()
    found = load_inputs(game)
    assert found.speeds == {} and found.results["pitch-0001"].outcome == "ball"
    assert inputs_path(game).with_name("inputs.v2.sqlite").is_file()


def test_アプリが書けるように入力の無い試合でも表を作る(tmp_path):
    ws = Workspace(tmp_path / "games" / "g1")
    prepare_inputs(ws)
    assert inputs_path(ws).is_file() and load_inputs(ws).truth is None


def test_アプリで直した投球かどうかで評価する(game):
    load_inputs(game)
    _edit(game, "UPDATE pitch_truth SET is_pitch = 0 WHERE pitch_id = 'pitch-0001'")
    truth = truth_of(game)
    assert (truth.labels, truth.unsure, truth.missed) == ({"pitch-0001": False, "pitch-0002": False}, 1, 2)
    (game.reports / "truth.csv").unlink()
    assert truth_of(game).missed is None  # 数えていないものを0とみなすと、取りこぼしが無いことになる
