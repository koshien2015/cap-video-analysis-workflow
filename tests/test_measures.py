"""残した計算を使っても、全部を計算し直したときと同じになること。"""

import sqlite3
from contextlib import closing

import pytest

from cap_game_analysis import engine
from cap_game_analysis import measures as kept
from cap_game_analysis.at_bat_rows import at_bats_of
from cap_game_analysis.dashboard import build_data
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.inputs import load_inputs
from cap_game_analysis.measures import FILE, prepare
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.store import build_database
from cap_game_analysis.workspace import Workspace, read_json, write_json
from helpers import person
from test_dashboard import _marked, _points
from test_pitcher_report import _track


def _build(root):
    build_database(root / "games", root / "cap.sqlite")
    with closing(sqlite3.connect(root / "cap.sqlite")) as db:
        tables = [t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY 1")]
        rows = {t: sorted(map(repr, db.execute(f"SELECT * FROM {t}"))) for t in tables}
    return rows, build_data(root / "cap.sqlite", root / "games")


@pytest.fixture
def counted(monkeypatch):
    """計算した回数。"""
    calls = {"measure_features": 0, "measure_row": 0, "batter_side": 0, "setup_of": 0}
    for name in calls:
        def count(*args, _name=name, _real=getattr(kept, name)):
            calls[_name] += 1
            return _real(*args)
        monkeypatch.setattr(kept, name, count)

    def taken():
        found = tuple(calls.values())
        calls.update(dict.fromkeys(calls, 0))
        return found
    return taken


@pytest.fixture
def ws(tmp_path):
    ws = _marked(tmp_path, "g1", count=4)
    _points(ws)
    load_inputs(ws)
    return ws


def _set(ws, sql, *values):
    with closing(sqlite3.connect(ws.root.parent.parent / "inputs.sqlite")) as db, db:
        assert db.execute(sql, values).rowcount


def _same_as_scratch(root):
    found = _build(root)
    (root / FILE).unlink()
    assert found == _build(root)


def test_変わらなければ計算せず結果や球種を直しても同じ数値を使う(tmp_path, ws, counted):
    first = _build(tmp_path)
    features, rows, sides, _ = counted()
    assert (features, rows, sides) == (4, 3, 3)  # 投球練習のコースは測らない
    assert _build(tmp_path) == first and counted() == (0, 0, 0, 0)
    _set(ws, "UPDATE pitch_results SET outcome = 'foul', pitch_type = 2 WHERE pitch_id = 'pitch-0003'")
    assert _build(tmp_path) != first and counted() == (0, 0, 0, 0)
    _same_as_scratch(tmp_path)


def _fix_release(ws):
    _set(ws, "INSERT INTO release_fixes VALUES ('g1', 'pitch-0002', 42)")


def _move_cap(ws):
    _set(ws, "UPDATE cap_points SET x = x + 40 WHERE pitch_id = 'pitch-0002'")


def _bounce(ws):
    _set(ws, "UPDATE cap_points SET bounced = 1 WHERE pitch_id = 'pitch-0002' AND frame_index = "
             "(SELECT max(frame_index) - 5 FROM cap_points WHERE pitch_id = 'pitch-0002')")


def _new_pose(ws):
    write_json(ws.pitch_dir("pitch-0002") / "pitcher.pose.json", to_pose_json(_track(30, 9), "pitch-0002", 30, "v", {}))


def _new_batter(ws):
    track = PoseTrack("batter", tuple(PoseSample(i, i / 30, 2, person(dx=1300, dy=300)) for i in range(70)))
    write_json(ws.pitch_dir("pitch-0002") / "batter.pose.json", to_pose_json(track, "pitch-0002", 30, "v", {}))


def _config(ws, change):
    path = ws.root / "config.json"
    config = read_json(path)
    change(config)
    write_json(path, config)


def _move_plate(ws):
    _config(ws, lambda c: c["marks"].update(plate=[[x + 0.002, y] for x, y in c["marks"]["plate"]]))


def _move_batter(ws):
    """打者の位置が反対側なら、投げる向きも変わる。1球はリリースが見つからなくなる。"""
    _config(ws, lambda c: c["roles"].update(pitcher_roi=[0.6, 0.5, 0.4, 0.5], batter_roi=[0.0, 0.4, 0.3, 0.2]))


@pytest.mark.parametrize("change, expected", [
    (_fix_release, (1, 1, 0, 0)), (_move_cap, (0, 1, 0, 0)), (_bounce, (0, 1, 0, 0)), (_new_pose, (1, 1, 0, 0)),
    (_new_batter, (0, 1, 1, 0)), (_move_plate, (0, 3, 3, 1)), (_move_batter, (4, 2, 0, 0))])
def test_もとになるものが変わった球だけを計算し直す(tmp_path, ws, counted, change, expected):
    first = _build(tmp_path)
    counted()
    change(ws)
    assert _build(tmp_path) != first
    features, rows, sides, setups = counted()
    # 計算し直すときの setup_of は、残したカメラを受け取る分が1回ある
    assert (features, rows, sides, setups - 1) == expected
    _same_as_scratch(tmp_path)


def test_計算方法が変われば全部を計算し直す(tmp_path, ws, counted, monkeypatch):
    first = _build(tmp_path)
    before = counted()
    monkeypatch.setattr(kept, "_program", lambda: "新しい版")
    assert _build(tmp_path) == first and counted() == before


def test_先に計算しておけば画面では計算しない(tmp_path, ws, counted):
    prepare(ws)
    assert counted()[:2] == (4, 4)
    at_bats_of(ws)
    counted()
    _build(tmp_path)
    assert counted() == (0, 0, 0, 0)


def test_残した値が壊れているか使えなくても正しい結果を出す(tmp_path, ws):
    first = _build(tmp_path)
    (tmp_path / FILE).write_bytes(b"broken" * 1000)
    assert _build(tmp_path) == first
    with closing(sqlite3.connect(tmp_path / FILE)) as db:
        assert db.execute("SELECT count(*) FROM measures").fetchone()[0]


def test_ほかで使っていて残せなくても止まらない(tmp_path, ws, monkeypatch):
    monkeypatch.setattr(kept, "WAIT_SEC", 0.01)
    first = _build(tmp_path)
    with closing(sqlite3.connect(tmp_path / FILE)) as db:
        db.execute("BEGIN EXCLUSIVE")
        assert _build(tmp_path) == first
    assert (tmp_path / FILE).stat().st_size


def test_無くなった映像の分は残さない(tmp_path, ws):
    other = _marked(tmp_path, "g2", count=2)
    prepare(ws)
    prepare(other)
    ws.root.rename(tmp_path / "away")
    write_json(other.pitch_dir("pitch-0002") / "pitcher.pose.json", to_pose_json(_track(30, 9), "pitch-0002", 30, "v", {}))
    prepare(other)
    with closing(sqlite3.connect(tmp_path / FILE)) as db:
        assert db.execute("SELECT DISTINCT game_id FROM measures").fetchall() == [("g2",)]


def test_gamesの外に置いた映像は作業フォルダの中に残す(tmp_path, ws):
    outside = ws.root.rename(tmp_path / "away")
    prepare(Workspace(outside))
    assert (outside / FILE).is_file() and not (tmp_path / FILE).exists() and not (tmp_path.parent / FILE).exists()


def test_解析の最後に計算しておき失敗しても解析は失敗にしない(tmp_path, ws, monkeypatch, capsys):
    monkeypatch.setattr(engine.cli, "main", lambda args: 0)
    monkeypatch.setattr(engine.game_setup, "analyze_args", lambda root, game: [])
    monkeypatch.setattr(engine, "needs_tracking", lambda ws, model: False)
    args = ["analyze", "--workspace", str(tmp_path), "--game", "g1"]
    assert engine.main(args) == 0 and (tmp_path / FILE).is_file()

    def fail(ws):
        raise TruthError("リリースが区間の外")
    monkeypatch.setattr(engine, "prepare", fail)
    assert engine.main(args) == 0
    assert "リリースが区間の外" in capsys.readouterr().err
