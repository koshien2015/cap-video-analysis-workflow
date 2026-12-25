"""アプリの打席の画面に要るものを出し、直しとスコアブックの結び付けを保存する。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .at_bat_rows import AtBatRow, at_bats_of, own_rows
from .at_bats import RESULTS
from .config import ConfigError
from .evaluate import TruthError, read_events
from .game_setup import game_of, is_analyzed
from .inputs import forget_batters, load_inputs, load_links, remove_links, save_at_bat_fixes, true_pitch_ids
from .labels import OUTCOME_LABELS, PITCH_TYPES
from .matches import match_of, scorebook_of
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


def _row(r: AtBatRow) -> dict:
    return {"seq": r.seq, "inning": r.inning, "half": r.half, "batter": r.batter, "side": r.side, "result": r.result, "status": r.status, "note": r.note}


def match_sheet(workspace: Path, game: str) -> dict:
    """この映像が入る試合と、全部の映像を通した打席。"""
    ws = game_of(workspace, game)
    match = match_of(ws)
    analyzed = [is_analyzed(Workspace(ws.root.parent / v)) for v in match.videos]
    rows = at_bats_of(Workspace(ws.root.parent / match.videos[analyzed.index(True)])) if any(analyzed) else []
    return {"name": match.name, "playedOn": match.played_on, "venue": match.venue,
            "videos": [{"id": v, "analyzed": done} for v, done in zip(match.videos, analyzed)],
            "rows": [{**_row(r), "pitches": [{"video": p.video, "id": p.pitch_id, "count": p.count} for p in r.pitches]} for r in rows]}


def sheet(workspace: Path, game: str) -> dict:
    ws = game_of(workspace, game)
    links = [{"fromPitch": link.from_pitch, "half": link.half, "inning": link.inning, "scorebookId": link.scorebook_id,
              "playedOn": link.book.get("date") or "", "top": link.book["teams"].get("top") or "", "bottom": link.book["teams"].get("bottom") or "",
              "atBats": [{"order": a.order, "inning": a.inning, "batter": a.batter, "result": RESULTS.get(a.result or 0, "")}
                         for a in at_bats(link.book, link.half, link.inning)]} for link in load_links(ws)]
    rows = [{**_row(r), "order": r.order, "pinned": r.pinned, "pitches": [{"id": p.pitch_id, "count": p.count} for p in r.pitches]}
            for r in own_rows(ws, at_bats_of(ws))]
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


def _forget_later(ws: Workspace) -> None:
    """結び付けの無い後の映像は、前の映像の続きとして読むので、選んだ打者の番号も意味が変わる。"""
    videos = match_of(ws).videos
    for name in videos[videos.index(ws.root.name) + 1:]:
        later = Workspace(ws.root.parent / name)
        links = load_links(later)
        forget_batters(later, links[0].from_pitch if links else None)
        if links:
            break


def link(workspace: Path, game: str, revision: str, scorebook: str, half: str, inning: int, from_pitch: str) -> None:
    ws = game_of(workspace, game)
    _expect(ws, revision)
    if half not in HALVES or inning < 1:
        raise TruthError("表か裏と、1以上の回を選んでください")
    connect(ws, scorebook, half, inning, from_pitch)
    _forget_later(ws)


def unlink(workspace: Path, game: str, revision: str, from_pitch: str) -> None:
    ws = game_of(workspace, game)
    _expect(ws, revision)
    remove_links(ws, from_pitch)
    _forget_later(ws)
