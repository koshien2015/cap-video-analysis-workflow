"""比べる球の選び方。人の入力は読むだけで、書き込まない。"""

import sqlite3
from contextlib import closing

from cap_game_analysis.inputs import inputs_path, open_inputs
from cap_game_analysis.pose3d.targets import read_targets
from cap_game_analysis.workspace import Workspace, write_json


def workspace(tmp_path):
    ws = Workspace(tmp_path / "games" / "g1")
    write_json(ws.detection / "pitch-events.json", {"fps": 30.0, "events": [
        {"pitch_id": f"pitch-000{i}", "is_pitch": i != 3, "start_frame": 0, "end_frame": 90, "start_sec": 0} for i in (1, 2, 3)]})
    return ws


def test_入力が無ければ自動の判定を使い表を作らない(tmp_path):
    ws = workspace(tmp_path)
    assert read_targets(ws) == {"pitch-0001": None, "pitch-0002": None}
    assert not inputs_path(ws).exists()


def test_人が投球とした球と直したリリースを読み入力には書かない(tmp_path):
    ws = workspace(tmp_path)
    with open_inputs(inputs_path(ws)) as db:
        db.executemany("INSERT INTO pitch_truth (game_id, pitch_id, is_pitch, memo) VALUES ('g1', ?, ?, '')", [("pitch-0001", 0), ("pitch-0003", 1)])
        db.execute("INSERT INTO release_fixes (game_id, pitch_id, release_frame) VALUES ('g1', 'pitch-0003', 42)")
    before = inputs_path(ws).read_bytes()
    with closing(sqlite3.connect(inputs_path(ws), isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")  # アプリが書いている途中でも読める
        assert read_targets(ws) == {"pitch-0003": 42}
        other.execute("ROLLBACK")
    assert inputs_path(ws).read_bytes() == before
