import sqlite3
from contextlib import closing

import pytest

from cap_game_analysis.catch import CATCH_FILE
from cap_game_analysis.evaluate import TruthError, read_events
from cap_game_analysis.inputs import inputs_path, load_inputs
from cap_game_analysis.mean_speed import average_kmh, load_catches
from cap_game_analysis.store import build_database
from cap_game_analysis.dashboard import _source
from cap_game_analysis.workspace import read_json, write_json
from test_dashboard import _marked, _points
from test_engine import _sample

KEY = "pitch-0002"


def test_投捕間とコマ数から平均を出す():
    # 9.22m を 0.6秒
    assert average_kmh(100, 118, 30, 9.22) == pytest.approx(55.3, abs=0.05)
    assert average_kmh(200, 236, 60, 9.22) == pytest.approx(55.3, abs=0.05)
    assert average_kmh(100, 118, 30, 10.0) == 60


@pytest.mark.parametrize("catch", [100, 90, 101, 400])
def test_リリースより前や有り得ない速さは出さない(catch):
    assert average_kmh(100, catch, 30, 9.22) is None


def test_アプリと同じ答えを出す():
    """画面では待たせずに計算するので、同じ式がアプリの shared/mean-speed.ts にもある。"""
    cases = [(100, 118, 30, 9.22), (100, 117, 29.97, 9.22), (200, 236, 59.94, 9.22), (100, 118, 30, 10.0), (100, 100, 30, 9.22),
             (100, 90, 30, 9.22), (100, 101, 30, 9.22), (100, 400, 30, 9.22)]
    found = [{"release": r, "caught": c, "fps": fps, "distanceM": d, "kmh": average_kmh(r, c, fps, d)} for r, c, fps, d in cases]
    assert found == _sample("mean-speed.json", found)


@pytest.fixture
def ws(tmp_path):
    ws = _marked(tmp_path, "g1", count=4)
    _points(ws)
    load_inputs(ws)
    return ws


def _auto(ws, frame):
    write_json(ws.reports / CATCH_FILE, {"version": "x", "frames": {KEY: frame}})


def _set(ws, sql, *values):
    with closing(sqlite3.connect(inputs_path(ws))) as db, db:
        db.execute(sql, values)


def _fix(ws, frame):
    _set(ws, "INSERT OR REPLACE INTO catch_fixes VALUES ('g1', ?, ?)", KEY, frame)


def _row(tmp_path):
    build_database(tmp_path / "games", tmp_path / "cap.sqlite")
    with closing(sqlite3.connect(tmp_path / "cap.sqlite")) as db:
        return db.execute("SELECT release_sec, catch_frame, catch_source, mean_kmh, speed_kmh FROM pitches WHERE pitch_id = ?", (KEY,)).fetchone()


def _outcome(ws, outcome):
    _set(ws, "INSERT OR REPLACE INTO pitch_results VALUES ('g1', ?, ?, 0, '')", KEY, outcome)


def test_自動の捕球から平均を出しスピードガンの値とは別に入れる(tmp_path, ws):
    _outcome(ws, "ball")
    assert _row(tmp_path)[1:] == (None, None, None, None)
    release = round(_row(tmp_path)[0] * read_events(ws)["fps"])
    _auto(ws, release + 18)
    _set(ws, "INSERT INTO pitch_speeds VALUES ('g1', ?, 92)", KEY)
    assert _row(tmp_path)[1:] == (release + 18, "auto", pytest.approx(55.3, abs=0.1), 92)


def test_人の直しを優先し捕球なしなら平均を出さない(tmp_path, ws):
    _outcome(ws, "swinging_strike")
    release = round(_row(tmp_path)[0] * read_events(ws)["fps"])
    _auto(ws, release + 15)
    _fix(ws, release + 18)
    assert _row(tmp_path)[1:4] == (release + 18, "human", pytest.approx(55.3, abs=0.1))
    _fix(ws, None)
    assert _row(tmp_path)[1:4] == (None, "human", None)


@pytest.mark.parametrize("outcome", ["foul", "in_play_out", "in_play_hit", "hit_by_pitch"])
def test_捕手まで届いていない球は自動の捕球を使わない(tmp_path, ws, outcome):
    _outcome(ws, "ball")
    release = round(_row(tmp_path)[0] * read_events(ws)["fps"])
    _auto(ws, release + 18)
    _outcome(ws, outcome)
    assert _row(tmp_path)[1:4] == (None, None, None)


def test_捕球の前に床に着いた球は平均を出さない(tmp_path, ws):
    _outcome(ws, "ball")
    release = round(_row(tmp_path)[0] * read_events(ws)["fps"])
    _auto(ws, release + 18)
    _set(ws, "UPDATE cap_points SET bounced = 1 WHERE pitch_id = ? AND frame_index = "
             "(SELECT max(frame_index) FROM cap_points WHERE pitch_id = ? AND frame_index < ?)", KEY, KEY, release + 18)
    assert _row(tmp_path)[1:4] == (release + 18, "auto", None)


def test_投捕間は設定の値を使い印が無ければ標準の長さとみなす(ws):
    _fix(ws, 58)
    config = read_json(ws.root / "config.json")
    write_json(ws.root / "config.json", {**config, "marks": {**config["marks"], "distance_m": 10.0}})
    assert load_catches(ws).of(KEY, 40, 30, "").kmh == 60
    write_json(ws.root / "config.json", {k: v for k, v in config.items() if k != "marks"})
    assert load_catches(ws).of(KEY, 40, 30, "").kmh == pytest.approx(55.3, abs=0.05)


def test_区間の外の直しは知らせる(ws):
    _fix(ws, 10 ** 6)
    with pytest.raises(TruthError, match=KEY):
        load_catches(ws)


def test_捕球が変わればページを作り直す(tmp_path, ws):
    before = _source(tmp_path)
    _auto(ws, 60)
    assert _source(tmp_path) != before


def test_捕球の直しをCSVで取り込める(ws):
    (ws.reports / "catch-fixes.csv").write_text(f"pitch_id,catch_frame\n{KEY},55\npitch-0003,\n", encoding="utf-8")
    assert load_inputs(ws).catch_fixes == {KEY: 55, "pitch-0003": None}
    (ws.reports / "catch-fixes.csv").write_text(f"pitch_id,catch_frame\n{KEY},x\n", encoding="utf-8")
    with pytest.raises(TruthError, match="捕球"):
        load_inputs(ws)
