import sqlite3
from contextlib import closing

import pytest

from cap_game_analysis import scorebook
from cap_game_analysis.at_bat_review import match_sheet
from cap_game_analysis.at_bat_rows import at_bats_of
from cap_game_analysis.at_bat_rows import main as at_bats_main
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.inputs import SCHEMAS, VERSION, inputs_path, load_links
from cap_game_analysis.store import build_database
from cap_game_analysis.workspace import Workspace, write_json
from test_pitcher_report import _game

ID = "00000000-1111-2222-3333-444444444444"
OUTCOMES = ["called_strike", "ball", "swinging_strike", "foul", "swinging_strike", "in_play_hit"]


def _server(pitches=()):
    """scoresheet の口が返すもの。名前は架空。"""
    def at(player, result):
        return {"player_id": player, "result": result, "pitcher_id": 9, "is_first": 0}
    return {
        f"game/{ID}": {"game_date": "2026-01-02", "first_team_name": "先攻", "last_team_name": "後攻", "author": "記録者"},
        f"game_member/{ID}": [{"player_id": n, "name": f"選手{n}", "batting_side": n % 2} for n in (1, 2, 3)],
        f"batting_detail/{ID}/1": [[]],
        f"batting_detail/{ID}/0": [[at(1, 1), at(1, 3)], [at(2, 5)], [at(3, 10), None]],
        f"pitching_detail/{ID}/detail": list(pitches),
    }


@pytest.fixture
def online(monkeypatch):
    replies = _server()
    monkeypatch.setattr(scorebook, "_get", lambda url: replies[url.removeprefix(scorebook.API + "/")])
    return replies


def _pitch(row, col, count, batting, kind=0, zone=2):
    return {"is_first": 0, "row_number": row, "col_number": col, "count": count, "row": zone, "col": 2, "type": kind, "batting": batting}


def test_URLからも試合IDからも読める():
    assert scorebook.game_id_of(f"https://cap-scorebook.com/game/{ID}/") == ID
    assert scorebook.game_id_of(ID.upper()) == ID
    with pytest.raises(TruthError):
        scorebook.game_id_of("https://cap-scorebook.com/")


def test_打順の順に並べアウトの数で回を分ける(online):
    book = scorebook.fetch(ID)
    first = scorebook.at_bats(book, "bottom", 1)
    assert [(a.batter, a.inning, a.result) for a in first] == [("選手1", 1, 1), ("選手2", 1, 5), ("選手3", 1, 10), ("選手1", 2, 3)]
    assert first[0].side == "右打者" and first[1].side == "左打者"
    assert [a.batter for a in scorebook.at_bats(book, "bottom", 2)] == ["選手1"]
    with pytest.raises(TruthError, match="3回の裏"):
        scorebook.at_bats(book, "bottom", 3)
    assert "記録者" not in str(book)


def test_先発の名簿にいない交代選手は登録選手の一覧から名前を引く(online):
    online[f"batting_detail/{ID}/0"][0][1]["player_id"] = 7
    online["player/list"] = [{"id": n, "name": f"登録{n}", "batting_side": 1, "team_name": "所属"} for n in (1, 7, 8)]
    book = scorebook.fetch(ID)
    assert [(a.batter, a.side) for a in scorebook.at_bats(book, "bottom", 1)] == [
        ("選手1", "右打者"), ("選手2", "左打者"), ("選手3", "右打者"), ("登録7", "右打者")]
    assert set(book["players"]) == {"1", "2", "3", "7"}


def test_登録選手の一覧にもいない打者は不明とする(online):
    online[f"batting_detail/{ID}/0"][0][1]["player_id"] = 7
    online["player/list"] = []
    assert scorebook.at_bats(scorebook.fetch(ID), "bottom", 2)[0].batter == "不明"


def test_1球ごとの記録は投げた順に並べ見逃しはコースで分けボークは除く(online):
    online[f"pitching_detail/{ID}/detail"] = [_pitch(2, 1, 3, 1, kind=5), _pitch(2, 1, 1, 9), _pitch(2, 1, 2, 9, zone=0), _pitch(2, 1, 4, 17)]
    hit = scorebook.at_bats(scorebook.fetch(ID), "bottom", 1)[1]
    assert [p.outcome for p in hit.pitches] == ["called_strike", "ball", "in_play_hit"]
    assert hit.pitches[2].pitch_type == 5


def test_つながらないときは終了コード2で前の結び付けを残す(tmp_path, monkeypatch, capsys):
    ws = Workspace(tmp_path / "games" / "g1")
    write_json(ws.detection / "pitch-events.json", {"events": []})
    assert scorebook.main(["--out", str(ws.root), "--game", ID, "--half", "top", "--api", "http://127.0.0.1:9"]) == 2
    assert "読めませんでした" in capsys.readouterr().err
    assert load_links(ws) == []


def _labelled_game(tmp_path, outcomes):
    ws = _game(tmp_path, "g1", [{"name": "投手", "from_pitch": "pitch-0001"}], len(outcomes))
    lines = [f"pitch-{i:04d},{o},," for i, o in enumerate(outcomes, 1)]
    (ws.reports / "pitch-results.csv").write_text("\n".join(["pitch_id,outcome,pitch_type,memo", *lines]), encoding="utf-8")
    return ws


def test_結び付けると打者とカウントが集計に入り通信せずに作り直せる(tmp_path, online, monkeypatch, capsys):
    ws = _labelled_game(tmp_path, OUTCOMES)
    assert scorebook.main(["--out", str(ws.root), "--game", ID, "--half", "bottom"]) == 0
    monkeypatch.setattr(scorebook, "_get", lambda url: pytest.fail("通信した"))
    build_database(ws.root.parent, tmp_path / "cap.sqlite")
    with closing(sqlite3.connect(tmp_path / "cap.sqlite")) as db:
        rows = db.execute("SELECT batter, inning, half, result, status FROM at_bats ORDER BY seq").fetchall()
        assert rows == [("選手1", 1, "bottom", "三振", "一致"), ("選手2", 1, "bottom", "一塁打", "一致")]
        pitches = db.execute("SELECT at_bat_key, at_bat_pitch, balls, strikes, label_source FROM pitches ORDER BY pitch_id").fetchall()
        assert pitches[3] == ("g1/1", 4, 1, 2, "human") and pitches[5] == ("g1/2", 1, 0, 0, "human")
    assert at_bats_main(["--out", str(ws.root)]) == 0
    assert "選手2" in capsys.readouterr().out
    assert scorebook.main(["--out", str(ws.root), "--unlink"]) == 0
    assert {r.status for r in at_bats_of(ws)} == {"仮"}


def test_入力していない球はスコアブックの1球ごとの記録で埋める(tmp_path, online):
    online[f"pitching_detail/{ID}/detail"] = [_pitch(1, 1, 1, 8, 5), _pitch(1, 1, 2, 9, 1), _pitch(1, 1, 3, 8, 0), _pitch(2, 1, 1, 1, 2)]
    ws = _labelled_game(tmp_path, ["swinging_strike", "", "", "in_play_hit"])
    assert scorebook.main(["--out", str(ws.root), "--game", ID, "--half", "bottom"]) == 0
    build_database(ws.root.parent, tmp_path / "cap.sqlite")
    with closing(sqlite3.connect(tmp_path / "cap.sqlite")) as db:
        rows = db.execute("SELECT outcome, pitch_type, label_source FROM pitches ORDER BY pitch_id").fetchall()
    assert rows[1] == ("見送りストライク", "カーブ", "scorebook") and rows[2] == ("空振り", "ストレート", "scorebook")
    assert rows[0][2] == rows[3][2] == "human"
    write_json(ws.reports / "summary.json", {})
    booked = [p["booked"] for r in match_sheet(tmp_path, "g1")["rows"] for p in r["pitches"]]
    assert booked[1:3] == ["called_strike", "swinging_strike"]


def test_途中から攻守が入れ替わる映像は区間ごとに結び付ける(tmp_path, online):
    ws = _labelled_game(tmp_path, ["in_play_hit", *OUTCOMES[:5]])
    assert scorebook.main(["--out", str(ws.root), "--game", ID, "--half", "bottom", "--from-pitch", "pitch-0002"]) == 0
    rows = at_bats_of(ws)
    assert [(r.status, r.batter, len(r.pitches)) for r in rows] == [("仮", None, 1), ("一致", "選手1", 5)]
    assert scorebook.main(["--out", str(ws.root), "--game", ID, "--half", "bottom", "--from-pitch", "pitch-0099"]) == 2


def test_結果もスコアブックも無い試合は打席を作らない(tmp_path):
    assert at_bats_of(_labelled_game(tmp_path, ["", ""])) == []


def test_前の版のSQLiteは控えを取ってから表を足す(tmp_path):
    ws = _labelled_game(tmp_path, OUTCOMES)
    path = inputs_path(ws)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMAS[1] + "PRAGMA user_version = 1;")
        db.execute("INSERT INTO release_fixes VALUES ('other', 'pitch-0001', 5)")
    assert at_bats_of(ws)
    for p in (path, path.with_name("inputs.v1.sqlite")):
        with closing(sqlite3.connect(p)) as db:
            assert db.execute("SELECT * FROM release_fixes").fetchall() == [("other", "pitch-0001", 5)]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (VERSION,)
