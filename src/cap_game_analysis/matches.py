"""試合と映像の対応。1試合は1本以上の映像で、games の下の1フォルダが映像1本に当たる。

フォルダ、引数、表の列に残る game は、映像を指す。解析した結果と入力をそのまま使うため、名前は変えていない。
まとめていない映像は、それだけで1試合とみなす。このときの日付と会場は config.json の game から取る。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from .config import ConfigError
from .inputs import FILE, load_links, open_inputs
from .pitches import game_config
from .workspace import Workspace

RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)
"""Windows でフォルダの名前に使えない語"""


@dataclass(frozen=True)
class Match:
    name: str
    """試合を見分ける名前。同じ名前の試合は作らない"""
    played_on: str
    venue: str
    videos: tuple[str, ...]
    """映像のフォルダの名前。撮った順"""


def check_name(name: str) -> None:
    """試合の名前は、映像のフォルダの名前にも使う。"""
    if (not name or len(name) > 60 or name != name.strip() or name.startswith((".", "-")) or name.endswith(".")
            or re.search(r'[\\/:*?"<>|\x00-\x1f%#]', name) or RESERVED.fullmatch(name)):
        raise ConfigError('試合の名前は60文字までで、\\ / : * ? " < > | % # を使わずに付けてください')


def check_match(match: Match) -> None:
    check_name(match.name)
    try:
        if match.played_on:
            date.fromisoformat(match.played_on)
    except ValueError as exc:
        raise ConfigError("試合の日付は 2026-12-20 の形で書いてください") from exc


def _alone(folder: Path) -> Match:
    try:
        own = game_config(Workspace(folder)).game
    except (ConfigError, OSError, ValueError):
        return Match(folder.name, "", "", (folder.name,))  # 壊れた設定は、一覧がその映像に理由を付ける
    return Match(folder.name, own.played_on, own.venue, (folder.name,))


def _saved(workspace: Path) -> list[Match]:
    if not (workspace / FILE).is_file():
        return []
    with open_inputs(workspace / FILE) as db:
        rows = db.execute("SELECT match_id, name, played_on, venue, game_id FROM matches JOIN match_videos USING (match_id) "
                          "ORDER BY match_id, position").fetchall()
    found: dict[int, Match] = {}
    for key, name, played_on, venue, video in rows:
        old = found.get(key, Match(name, played_on, venue, ()))
        found[key] = replace(old, videos=(*old.videos, video))
    return list(found.values())


def load_matches(workspace: Path) -> list[Match]:
    """日付の順。フォルダを消した映像は出さない。"""
    folders = {d.name: d for d in sorted((workspace / "games").glob("*")) if d.is_dir()}
    saved = [replace(m, videos=tuple(v for v in m.videos if v in folders)) for m in _saved(workspace)]
    known = {v for m in saved for v in m.videos}
    matches = [m for m in saved if m.videos] + [_alone(d) for name, d in folders.items() if name not in known]
    return sorted(matches, key=lambda m: (m.played_on, m.name))


def match_of(ws: Workspace) -> Match:
    """この映像の試合。games の外に置いたものは、それだけで1試合。"""
    found = load_matches(ws.root.parent.parent) if ws.root.parent.name == "games" else []
    return next((m for m in found if ws.root.name in m.videos), None) or _alone(ws.root)


def _free_name(wanted: str, taken: set[str]) -> str:
    names = (wanted, *(f"{wanted[:55]}-{n}" for n in range(2, 10_000)))
    return next(n for n in names if n.lower() not in taken)


def save_match(workspace: Path, match: Match) -> None:
    """この映像を、この順で1試合にまとめる。前の試合に残った映像は、前の日付と会場のまま別の試合にする。"""
    check_match(match)
    old = load_matches(workspace)
    known = {v for m in old for v in m.videos}
    if not match.videos or len(set(match.videos)) < len(match.videos) or set(match.videos) - known:
        raise ConfigError("試合の映像が正しくありません。読み直してください")
    write_match(workspace, match, old)


def write_match(workspace: Path, match: Match, old: list[Match]) -> None:
    """old は今ある試合。match には、まだフォルダの無い映像を入れてもよい。"""
    touched = [m for m in old if set(m.videos) & set(match.videos)]
    left = [replace(m, videos=rest) for m in touched if (rest := tuple(v for v in m.videos if v not in match.videos))]
    others = {m.name.lower() for m in old if m not in touched}
    if match.name.lower() in others:
        raise ConfigError(f"同じ名前の試合があります: {match.name}")
    taken = others | {match.name.lower()}
    with open_inputs(workspace / FILE) as db:
        for video in {v for m in (match, *touched) for v in m.videos}:
            db.execute("DELETE FROM match_videos WHERE game_id = ?", (video,))
        db.execute("DELETE FROM matches WHERE match_id NOT IN (SELECT match_id FROM match_videos)")
        for m in (match, *left):
            name = m.name if m is match else _free_name(m.name if m.name.lower() not in taken else m.videos[0], taken)
            taken.add(name.lower())
            key = db.execute("INSERT INTO matches (name, played_on, venue) VALUES (?,?,?)", (name, m.played_on, m.venue)).lastrowid
            db.executemany("INSERT INTO match_videos VALUES (?,?,?)", ((v, key, at) for at, v in enumerate(m.videos)))


def scorebook_of(ws: Workspace) -> str:
    """同じ試合の映像に結び付けたスコアブック。URL を映像ごとに貼らずに済ませる。"""
    videos = match_of(ws).videos
    return next((link.scorebook_id for v in videos for link in load_links(Workspace(ws.root.parent / v))), "")
