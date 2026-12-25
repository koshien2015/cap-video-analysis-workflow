"""アプリの打席の画面に要るものを出し、直しとスコアブックの結び付けを保存する。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .at_bat_rows import at_bats_of
from .at_bats import RESULTS
from .config import ConfigError
from .evaluate import TruthError, read_events
from .game_setup import game_of
from .inputs import load_inputs, load_links, remove_links, save_at_bat_fixes, true_pitch_ids
from .labels import OUTCOME_LABELS, PITCH_TYPES
from .matches import scorebook_of
from .scorebook import HALVES, at_bats, connect
from .workspace import Workspace


def _revision(ws: Workspace) -> str:
    links = [(link.from_pitch, link.scorebook_id, link.half, link.inning) for link in load_links(ws)]
    return hashlib.sha256(repr((sorted(load_inputs(ws).at_bats.items()), links)).encode()).hexdigest()[:16]


def _pitches(ws: Workspace) -> list[dict]:
    results, found = load_inputs(ws).results, []
    for pid in true_pitch_ids(ws, read_events(ws)["events"]):
        own = results.get(pid)
        if own and own.outcome == "no_batter":
            continue
        found.append({"id": pid, "outcome": OUTCOME_LABELS.get(own.outcome, "") if own else "",
                      "pitchType": PITCH_TYPES[own.pitch_type] if own and own.pitch_type is not None else ""})
    return found


def sheet(workspace: Path, game: str) -> dict:
    ws = game_of(workspace, game)
    links = [{"fromPitch": link.from_pitch, "half": link.half, "inning": link.inning, "scorebookId": link.scorebook_id,
              "playedOn": link.book.get("date") or "", "top": link.book["teams"].get("top") or "", "bottom": link.book["teams"].get("bottom") or "",
              "atBats": [{"order": a.order, "inning": a.inning, "batter": a.batter, "result": RESULTS.get(a.result or 0, "")}
                         for a in at_bats(link.book, link.half, link.inning)]} for link in load_links(ws)]
    rows = [{"seq": r.seq, "inning": r.inning, "half": r.half, "batter": r.batter, "side": r.side, "result": r.result, "status": r.status,
             "note": r.note, "order": r.order, "pinned": r.pinned,
             "pitches": [{"id": p.pitch_id, "count": p.count} for p in r.pitches]} for r in at_bats_of(ws)]
    return {"game": game, "revision": _revision(ws), "links": links, "scorebook": scorebook_of(ws), "rows": rows, "pitches": _pitches(ws),
            "fixes": [{"pitch": pid, "order": order} for pid, order in sorted(load_inputs(ws).at_bats.items())]}


def _expect(ws: Workspace, revision: str) -> None:
    if revision != _revision(ws):
        raise ConfigError("この試合の打席は、ほかの画面かコマンドで先に変わっています。読み直してください")


def save_fixes(workspace: Path, game: str, revision: str, text: str) -> None:
    """直しの全部を置き換える。守れない直しは書かずに断る。"""
    ws = game_of(workspace, game)
    _expect(ws, revision)
    wanted: list[dict[str, Any]] = json.loads(text)
    fixes = {f["pitch"]: f["order"] for f in wanted}
    if unknown := set(fixes) - {p["id"] for p in _pitches(ws)}:
        raise TruthError(f"打席を始められない球です: {', '.join(sorted(unknown))}")
    at_bats_of(ws, fixes)
    save_at_bat_fixes(ws, fixes)


def link(workspace: Path, game: str, revision: str, scorebook: str, half: str, inning: int, from_pitch: str) -> None:
    ws = game_of(workspace, game)
    _expect(ws, revision)
    if half not in HALVES or inning < 1:
        raise TruthError("表か裏と、1以上の回を選んでください")
    connect(ws, scorebook, half, inning, from_pitch)


def unlink(workspace: Path, game: str, revision: str, from_pitch: str) -> None:
    ws = game_of(workspace, game)
    _expect(ws, revision)
    remove_links(ws, from_pitch)
