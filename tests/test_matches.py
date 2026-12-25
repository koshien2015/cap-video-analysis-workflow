import io
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from cap_game_analysis.config import ConfigError
from cap_game_analysis.engine import games, main
from cap_game_analysis.matches import Match, load_matches, match_of, save_match
from cap_game_analysis.store import build_database
from cap_game_analysis.workspace import Workspace, read_json, write_json
from test_engine import PITCHERS
from test_pitcher_report import _game


@pytest.fixture
def root(tmp_path):
    """別々に解析した映像3本。日付は config.json にある。"""
    for name, day in (("a", "2026-03-01"), ("b", ""), ("c", "2026-02-01")):
        ws = _game(tmp_path, name, PITCHERS, 1)
        write_json(ws.root / "config.json", {**read_json(ws.root / "config.json"), "game": {"played_on": day, "venue": "体育館"}})
    return tmp_path


def _ws(root, name):
    return Workspace(root / "games" / name)


def test_まとめていない映像は1本で1試合とする(root):
    assert load_matches(root) == [Match("b", "", "体育館", ("b",)), Match("c", "2026-02-01", "体育館", ("c",)),
                                  Match("a", "2026-03-01", "体育館", ("a",))]
    assert match_of(_ws(root, "a")).played_on == "2026-03-01"


def test_何本かの映像を撮った順で1試合にまとめる(root):
    match = Match("開幕戦", "2026-03-01", "区民館", ("b", "a"))
    save_match(root, match)
    assert [m.name for m in load_matches(root)] == ["c", "開幕戦"]
    assert match_of(_ws(root, "a")) == match_of(_ws(root, "b")) == match
    assert [g["id"] for g in games(root)["games"]] == ["c", "b", "a"]
    save_match(root, Match("決勝", "2026-03-02", "", ("a", "b")))
    assert load_matches(root)[1] == Match("決勝", "2026-03-02", "", ("a", "b"))


def test_外した映像は日付を残して別の試合になる(root):
    save_match(root, Match("開幕戦", "2026-03-01", "区民館", ("a", "b", "c")))
    save_match(root, Match("開幕戦", "2026-03-01", "区民館", ("a",)))
    assert load_matches(root) == [Match("b", "2026-03-01", "区民館", ("b", "c")), Match("開幕戦", "2026-03-01", "区民館", ("a",))]
    save_match(root, Match("準決勝", "", "", ("a", "c")))
    assert [(m.name, m.videos) for m in load_matches(root)] == [("準決勝", ("a", "c")), ("b", ("b",))]


@pytest.mark.parametrize("match, reason", [
    (Match("C", "", "", ("a", "b")), "同じ名前"), (Match("開幕戦", "昨日", "", ("a",)), "日付"), (Match("a/b", "", "", ("a",)), "使わずに"),
    (Match("開幕戦", "", "", ()), "映像"), (Match("開幕戦", "", "", ("a", "a")), "映像"), (Match("開幕戦", "", "", ("a", "z")), "映像"),
])
def test_おかしなまとめ方は断り何も変えない(root, match, reason):
    before = load_matches(root)
    with pytest.raises(ConfigError, match=reason):
        save_match(root, match)
    assert load_matches(root) == before


def test_フォルダが無くなった映像は出さず設定の壊れた映像も並べる(root):
    save_match(root, Match("開幕戦", "2026-03-01", "", ("a", "b")))
    (root / "games" / "a").rename(root / "よけた")
    write_json(root / "games" / "c" / "config.json", {"知らない項目": 1})
    assert [(m.name, m.videos) for m in load_matches(root)] == [("c", ("c",)), ("開幕戦", ("b",))]
    (root / "よけた").rename(root / "games" / "a")
    assert load_matches(root)[-1].videos == ("a", "b")


def test_集計の表に試合の名前と何本目の映像かを入れる(root):
    save_match(root, Match("開幕戦", "2026-03-01", "", ("b", "a")))
    for name, video in (("a", "v1"), ("b", "v2"), ("c", "v3")):
        path = _ws(root, name).detection / "pitch-events.json"
        write_json(path, {**read_json(path), "video_id": video})
    build_database(root / "games", root / "cap.sqlite")
    with closing(sqlite3.connect(root / "cap.sqlite")) as db:
        rows = db.execute("SELECT game_id, match_name, video_number, played_on FROM games ORDER BY game_id").fetchall()
    assert rows == [("a", "開幕戦", 2, "2026-03-01"), ("b", "開幕戦", 1, "2026-03-01"), ("c", "c", 1, "2026-02-01")]


def test_アプリからまとめると新しい一覧を返す(root, capsys, monkeypatch):
    wanted = {"name": "開幕戦", "playedOn": "2026-03-01", "venue": "", "videos": ["a", "b"]}
    monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(wanted).encode())))
    assert main(["save-match", "--workspace", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["matches"][-1] == wanted
