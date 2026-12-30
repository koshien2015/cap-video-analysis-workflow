"""比べる球とリリースを、人の入力を読むだけで選ぶ。

inputs.load_inputs は、読むときにも CSV を取り込んで書き込むことがあるので、実験では使わない。
"""

from __future__ import annotations

import sqlite3
from contextlib import closing

from ..evaluate import read_events
from ..inputs import inputs_path
from ..labels import OUTCOME_LABELS, PITCH_TYPES
from ..workspace import Workspace


def _rows(ws: Workspace, table: str, *columns: str) -> list[tuple]:
    path = inputs_path(ws)
    if not path.is_file():
        return []
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as db:
        return db.execute(f"SELECT pitch_id, {', '.join(columns)} FROM {table} WHERE game_id = ?", (ws.root.name,)).fetchall()


def read_targets(ws: Workspace) -> dict[str, int | None]:
    """投球の番号と、人が直したリリースのコマ（直していなければ None）。"""
    truth, fixes = dict(_rows(ws, "pitch_truth", "is_pitch")), dict(_rows(ws, "release_fixes", "release_frame"))
    return {e["pitch_id"]: fixes.get(e["pitch_id"]) for e in read_events(ws)["events"]
            if (truth.get(e["pitch_id"]) if truth else e["is_pitch"])}


def read_labels(ws: Workspace) -> dict[str, str]:
    """球種と結果。推論には使わず、球を選ぶときの見出しにだけ使う。"""
    return {pid: "・".join(filter(None, ("" if kind is None else PITCH_TYPES[kind], OUTCOME_LABELS.get(outcome, ""))))
            for pid, kind, outcome in _rows(ws, "pitch_results", "pitch_type", "outcome")}
