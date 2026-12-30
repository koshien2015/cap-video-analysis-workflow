"""比べる球とリリースを、人の入力を読むだけで選ぶ。

inputs.load_inputs は、読むときにも CSV を取り込んで書き込むことがあるので、実験では使わない。
"""

from __future__ import annotations

import sqlite3
from contextlib import closing

from ..evaluate import read_events
from ..inputs import inputs_path
from ..workspace import Workspace


def read_targets(ws: Workspace) -> dict[str, int | None]:
    """投球の番号と、人が直したリリースのコマ（直していなければ None）。"""
    path, truth, fixes = inputs_path(ws), {}, {}
    if path.is_file():
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as db:
            truth, fixes = (dict(db.execute(f"SELECT pitch_id, {column} FROM {table} WHERE game_id = ?", (ws.root.name,)))
                            for table, column in (("pitch_truth", "is_pitch"), ("release_fixes", "release_frame")))
    return {e["pitch_id"]: fixes.get(e["pitch_id"]) for e in read_events(ws)["events"]
            if (truth.get(e["pitch_id"]) if truth else e["is_pitch"])}
