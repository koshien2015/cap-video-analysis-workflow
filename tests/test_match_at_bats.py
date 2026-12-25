"""映像をまたいだ打席。"""

import sqlite3
from contextlib import closing

import pytest

from cap_game_analysis import at_bat_review
from cap_game_analysis.at_bat_rows import at_bats_of, own_rows
from cap_game_analysis.engine import games
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.inputs import load_inputs, save_at_bat_fixes
from cap_game_analysis.matches import Match, save_match
from cap_game_analysis.store import build_database
from cap_game_analysis.workspace import Workspace, read_json, write_json
from test_pitcher_report import _game
from test_scorebook import ID, OUTCOMES, online  # noqa: F401


@pytest.fixture
def video(tmp_path):
    """結果まで入力した映像を1本足す。"""
    def add(name, outcomes, pitchers=({"name": "投手", "from_pitch": "pitch-0001"},)):
        ws = _game(tmp_path, name, list(pitchers), len(outcomes))
        write_json(ws.reports / "summary.json", {})
        path = ws.detection / "pitch-events.json"
        write_json(path, {**read_json(path), "video_id": name})
        rows = [f"pitch-{i:04d},{o},," for i, o in enumerate(outcomes, 1)]
        (ws.reports / "pitch-results.csv").write_text("\n".join(["pitch_id,outcome,pitch_type,memo", *rows]), encoding="utf-8")
        return ws
    return add


def _revision(root, name):
    return next(v["revision"] for v in at_bat_review.match_sheet(root, name)["videos"] if v["id"] == name)


def _places(rows):
    return [(r.result, [(p.video, int(p.pitch_id[-4:]), p.count) for p in r.pitches]) for r in rows]


def test_映像をまたぐ打席をつなぎカウントも続ける(tmp_path, video):
    a, b = video("a", ["in_play_out", "ball", "called_strike"]), video("b", ["ball", "in_play_hit", "ball"])
    assert len(at_bats_of(b)) == 2
    save_match(tmp_path, Match("開幕戦", "", "", ("a", "b")))
    rows = at_bats_of(b)
    assert _places(rows) == [("打球（アウト）", [("a", 1, (0, 0))]),
                             ("打球（安打）", [("a", 2, (0, 0)), ("a", 3, (1, 0)), ("b", 1, (1, 1)), ("b", 2, (2, 1))]),
                             ("", [("b", 3, (0, 0))])]
    assert _places(at_bats_of(a)) == _places(rows)
    assert [(r.seq, len(r.pitches)) for r in own_rows(b, rows)] == [(2, 2), (3, 1)]
    assert [g["atBats"] for g in games(tmp_path)["games"]] == [2, 2]
    save_at_bat_fixes(b, {"pitch-0001": None})
    assert [len(r.pitches) for r in at_bats_of(a)] == [1, 2, 2, 1]


def test_スコアブックは1本目に結び付ければ続きの映像にも当てはまる(tmp_path, video, online):  # noqa: F811
    a, b = video("a", OUTCOMES[:3]), video("b", OUTCOMES[3:])
    save_match(tmp_path, Match("開幕戦", "", "", ("a", "b")))
    at_bat_review.link(tmp_path, "a", _revision(tmp_path, "a"), ID, "bottom", 1, "")
    sheet = at_bat_review.match_sheet(tmp_path, "b")
    assert [(r["batter"], r["status"], [(p["video"], p["count"]) for p in r["pitches"]]) for r in sheet["rows"]] == [
        ("選手1", "一致", [("a", (0, 0)), ("a", (0, 1)), ("a", (1, 1)), ("b", (1, 2)), ("b", (1, 2))]), ("選手2", "一致", [("b", (0, 0))])]
    # 前の映像の結び付けを変えると、続きの映像で選んだ打者の番号も意味が変わる
    save_at_bat_fixes(b, {"pitch-0003": 1})
    at_bat_review.unlink(tmp_path, "a", _revision(tmp_path, "a"), "")
    assert load_inputs(b).at_bats == {"pitch-0003": None}
    at_bat_review.link(tmp_path, "b", _revision(tmp_path, "b"), ID, "bottom", 1, "")
    assert [r.status for r in at_bats_of(a)][0] == "仮"


def test_解析していない映像や結果の無い映像があっても残りの打席を出す(tmp_path, video):
    video("b", ["in_play_out"])
    video("c", ["", ""])
    Workspace(tmp_path / "games" / "a").reports.mkdir(parents=True)
    save_match(tmp_path, Match("開幕戦", "2026-03-01", "体育館", ("a", "b", "c")))
    sheet = at_bat_review.match_sheet(tmp_path, "a")
    assert [(v["id"], v["analyzed"]) for v in sheet["videos"]] == [("a", False), ("b", True), ("c", True)]
    assert (sheet["name"], sheet["playedOn"], sheet["venue"], len(sheet["rows"])) == ("開幕戦", "2026-03-01", "体育館", 1)
    write_json(tmp_path / "games" / "c" / "config.json", {"知らない項目": 1})
    assert len(at_bats_of(Workspace(tmp_path / "games" / "b"))) == 1
    with pytest.raises(TruthError):
        at_bats_of(Workspace(tmp_path / "games" / "a"))


def test_映像をまたぐ打席を集計の表には1回だけ入れる(tmp_path, video):
    video("a", ["ball"], pitchers=())
    video("b", ["ball", "in_play_out"])
    video("c", ["in_play_hit"])
    save_match(tmp_path, Match("開幕戦", "", "", ("a", "b", "c")))
    build_database(tmp_path / "games", tmp_path / "cap.sqlite")
    with closing(sqlite3.connect(tmp_path / "cap.sqlite")) as db:
        assert db.execute("SELECT at_bat_key, game_id FROM at_bats ORDER BY seq").fetchall() == [("a/1", "b"), ("a/2", "c")]
        assert db.execute("SELECT pitch_key, at_bat_key, balls FROM pitches ORDER BY pitch_key").fetchall() == [
            ("b/pitch-0001", "a/1", 1), ("b/pitch-0002", "a/1", 2), ("c/pitch-0001", "a/2", 0)]


def test_投球の間隔は映像ごとに比べる(tmp_path, video):
    """間合いの違う映像をまとめても、空きの判定を変えない。"""
    a, b = video("a", ["ball"] * 3), video("b", ["called_strike", "foul", "ball"])
    for ws, step in ((a, 10), (b, 40)):
        path = ws.detection / "pitch-events.json"
        data = read_json(path)
        for i, event in enumerate(data["events"]):
            event["start_sec"] = i * step
        write_json(path, data)
    save_match(tmp_path, Match("開幕戦", "", "", ("a", "b")))
    (row,) = at_bats_of(a)
    assert [p.count for p in row.pitches] == [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (3, 2)]


def test_前の映像の入力が途中なら続きとはみなさない(tmp_path, video):
    a = video("a", ["ball", "", ""])
    video("b", ["ball", "ball", "ball"])
    save_match(tmp_path, Match("開幕戦", "", "", ("a", "b")))
    for second, sizes in (("", [1, 3]), ("0", [4])):
        rows = ["pitch_id,truth_is_pitch,memo", "pitch-0001,1,", f"pitch-0002,{second},", f"pitch-0003,{second},"]
        (a.reports / "truth.csv").write_text("\n".join(rows), encoding="utf-8")
        assert [len(r.pitches) for r in at_bats_of(a)] == sizes
