"""試合ごとの作業フォルダを、集計用の SQLite 1つにまとめる。

元のデータは作業フォルダの骨格と入力 CSV で、SQLite はそこから毎回作り直す。表を直しても移行は要らない。
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .at_bat_rows import AtBatRow, Place, at_bats_of, labelled
from .config import GameConfig
from .course import COURSE_VERSION, SWEEP_FRACTION
from .course_rows import NO_BATTER, PRACTICE, Setup, load_setup, measure_row
from .evaluate import TruthError, read_events
from .features import measure_features
from .matches import match_of
from .pitches import Pitch, game_config, iter_pitches
from .trajectory import estimate
from .workspace import Workspace

SCHEMA = """
CREATE TABLE games (
  game_id TEXT PRIMARY KEY, video_id TEXT, match_name TEXT NOT NULL, video_number INTEGER NOT NULL,
  played_on TEXT, venue TEXT, camera_view TEXT NOT NULL, fps REAL NOT NULL
);
CREATE TABLE pitchers (
  pitcher_id TEXT PRIMARY KEY, name TEXT NOT NULL, team TEXT NOT NULL DEFAULT ''
);
CREATE TABLE pitches (
  pitch_key TEXT PRIMARY KEY, game_id TEXT NOT NULL REFERENCES games, pitcher_id TEXT NOT NULL REFERENCES pitchers,
  pitch_id TEXT NOT NULL, seq INTEGER NOT NULL, pitch_type TEXT, outcome TEXT, outcome_group TEXT NOT NULL,
  release_sec REAL, throwing_hand TEXT, note TEXT, label_source TEXT, at_bat_key TEXT REFERENCES at_bats, at_bat_pitch INTEGER,
  balls INTEGER, strikes INTEGER, speed_kmh REAL, UNIQUE (game_id, pitch_id)
);
CREATE TABLE at_bats (
  at_bat_key TEXT PRIMARY KEY, game_id TEXT NOT NULL REFERENCES games, seq INTEGER NOT NULL, inning INTEGER, half TEXT,
  batter TEXT, batter_side TEXT, result TEXT NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL
);
CREATE TABLE metrics (
  pitch_key TEXT NOT NULL REFERENCES pitches, metric TEXT NOT NULL, at_sec REAL, value REAL NOT NULL,
  release_error REAL, version TEXT NOT NULL
);
CREATE UNIQUE INDEX metrics_key ON metrics (pitch_key, metric, ifnull(at_sec, 1));
CREATE TABLE courses (
  pitch_key TEXT PRIMARY KEY REFERENCES pitches, x REAL, z REAL, extended INTEGER NOT NULL, bounced INTEGER NOT NULL,
  zone_bottom REAL, zone_top REAL, in_zone INTEGER, batter_side TEXT
);
CREATE TABLE trajectory (
  pitch_key TEXT NOT NULL REFERENCES pitches, at_sec REAL NOT NULL, px REAL NOT NULL, py REAL NOT NULL,
  x REAL NOT NULL, z REAL NOT NULL, bounced INTEGER NOT NULL, PRIMARY KEY (pitch_key, at_sec)
);
"""
"""balls と strikes は、投げる前のカウント。確かに言えない球は NULL。label_source は結果と球種の出どころ。
speed_kmh はスピードガンの表示を手で入れた値。測っていない球は NULL。
metrics の at_sec はリリースからの秒。1球に1つの値は NULL。
release_error は、リリースを1フレームずらしたときに値が変わる大きさ。
courses と trajectory の位置は m。カメラが1台なので、奥行きを仮定した推定。"""


def _teams(config: GameConfig, game: str, db: sqlite3.Connection) -> None:
    for span in config.pitchers:
        person = span.person or f"{game}_{span.name}"
        known = db.execute("SELECT team FROM pitchers WHERE pitcher_id = ?", (person,)).fetchone()
        if known and span.team and known[0] and known[0] != span.team:
            raise TruthError(f"{person} の team が {known[0]} と {span.team} で食い違っています。config.json の pitchers を確かめてください")
        db.execute("INSERT INTO pitchers VALUES (?,?,?) ON CONFLICT (pitcher_id) DO UPDATE SET team = excluded.team "
                   "WHERE pitchers.team = ''", (person, span.name, span.team))


def _add_course(db: sqlite3.Connection, key: str, setup: Setup, pitch: Pitch) -> None:
    release = pitch.release.frame
    if release is None or pitch.outcome == PRACTICE:
        return
    points, bounce = setup.points.get(pitch.pitch_id, {}), setup.bounces.get(pitch.pitch_id)
    row = measure_row(setup, pitch)
    course, zone, own = row["courses"][0] or (None, None), row["zone"], row["values"][SWEEP_FRACTION]
    side = None if row["side"] == NO_BATTER else row["side"]
    db.execute("INSERT INTO courses VALUES (?,?,?,?,?,?,?,?,?)", (
        key, *course, row["extended"], row["bounced"], zone and zone.bottom, zone and zone.top, row["in_zone"], side))
    db.executemany("INSERT INTO trajectory VALUES (?,?,?,?,?,?,?)", (
        (key, s.at_sec, s.px, s.py, s.x, s.z, s.bounced)
        for s in estimate(points, release, pitch.fps, setup.camera, setup.marks, bounce)))
    for name, value in own.items():
        if value is not None:
            moved = [abs(m[name] - value) for m in row["moved"] if m[name] is not None]
            db.execute("INSERT INTO metrics VALUES (?,?,?,?,?,?)",
                       (key, f"delivery_{name}", None, value, max(moved, default=None), COURSE_VERSION))


@contextmanager
def _named(ws: Workspace) -> Iterator[None]:
    """どの映像の誤りか分かるようにする。"""
    try:
        yield
    except TruthError as exc:
        raise TruthError(f"{ws.root.name}: {exc}") from exc


def _add_at_bats(db: sqlite3.Connection, spaces: list[Workspace]) -> dict[tuple[str, str], tuple[str, AtBatRow, Place]]:
    """打席は試合を通して1回だけ入れる。(映像, 投球) → その打席の番号と中身。"""
    games, places, done = {ws.root.name for ws in spaces}, {}, set()
    for ws in spaces:
        videos = match_of(ws).videos
        if videos[0] in done:
            continue
        done.add(videos[0])
        owner = ws.root.name
        with _named(ws):
            rows = at_bats_of(ws)
        for a in rows:
            # 球が映像に無い打席は、直前の打席の映像に付ける
            owner = next((p.video for p in a.pitches if p.video in games), owner)
            key = f"{videos[0]}/{a.seq}"
            db.execute("INSERT INTO at_bats VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (key, owner, a.seq, a.inning, a.half, a.batter, a.side, a.result, a.status, a.note))
            places |= {(p.video, p.pitch_id): (key, a, p) for p in a.pitches}
    return places


def _add_game(db: sqlite3.Connection, ws: Workspace) -> None:
    game, config, data = ws.root.name, game_config(ws), read_events(ws)
    people = {s.name: s.person or f"{game}_{s.name}" for s in config.pitchers}
    match = match_of(ws)
    db.execute("INSERT INTO games VALUES (?,?,?,?,?,?,?,?)", (
        game, data.get("video_id"), match.name, match.videos.index(game) + 1, match.played_on or None, match.venue or None,
        config.camera_view, data["fps"]))
    _teams(config, game, db)


def _add_pitches(db: sqlite3.Connection, ws: Workspace, places: dict[tuple[str, str], tuple[str, AtBatRow, Place]]) -> None:
    game, config, data = ws.root.name, game_config(ws), read_events(ws)
    people = {s.name: s.person or f"{game}_{s.name}" for s in config.pitchers}
    setup = load_setup(ws) if config.marks else None
    order: dict[str, int] = {}
    for original in iter_pitches(ws):
        at_bat, _, place = places.get((game, original.pitch_id), (None, None, None))
        pitch, source = labelled(original, place)
        pid, name = pitch.pitch_id, pitch.pitcher
        pitcher = people.get(name, f"{game}_{name}")
        order[pitcher] = order.get(pitcher, 0) + 1
        key = f"{game}/{pid}"
        release, hand = pitch.release.frame, pitch.release.throwing_hand
        features = measure_features(pitch.track, release, hand, data["fps"])
        db.execute("INSERT OR IGNORE INTO pitchers VALUES (?,?,?)", (pitcher, name, ""))
        db.execute("INSERT INTO pitches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            key, game, pitcher, pid, order[pitcher], pitch.pitch_type or None, pitch.outcome or None, pitch.group,
            None if release is None else release / data["fps"], hand,
            "・".join(v for v in (features.form.reason, pitch.memo) if v) or None,
            source, at_bat, place and place.number, *(place.count if place and place.count else (None, None)), pitch.speed_kmh))
        db.executemany("INSERT INTO metrics VALUES (?,?,?,?,?,?)", (
            (key, m.name, m.at_sec, m.value, m.release_error, m.version) for m in features.metrics
        ))
        if setup:
            _add_course(db, key, setup, pitch)


def build_database(games: Path, path: Path) -> tuple[list[str], list[str]]:
    """games の下の試合から作る。(入れた試合, config.json に pitchers が無いので省いた試合) を返す。

    途中で失敗したら、前の SQLite を残す。
    """
    spaces = [Workspace(d) for d in sorted(games.iterdir())
              if (d / "detection" / "pitch-events.json").is_file()] if games.is_dir() else []
    if not spaces:
        raise TruthError(f"解析した試合がありません: {games}")
    skipped = [ws.root.name for ws in spaces if not game_config(ws).pitchers]
    spaces = [ws for ws in spaces if ws.root.name not in skipped]
    if not spaces:
        raise TruthError(f"config.json に pitchers を書いた試合がありません（{', '.join(skipped)}）")
    videos: dict[str, str] = {}
    for ws in spaces:
        video = read_events(ws).get("video_id")
        if video in videos:
            raise TruthError(f"{videos[video]} と {ws.root.name} は同じ動画です。片方を games の外へ移してください")
        videos[video] = ws.root.name
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    os.close(fd)
    try:
        db = sqlite3.connect(temporary)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(SCHEMA)
            for ws in spaces:
                with _named(ws):
                    _add_game(db, ws)
            places = _add_at_bats(db, spaces)
            for ws in spaces:
                with _named(ws):
                    _add_pitches(db, ws, places)
            db.execute("DELETE FROM pitchers WHERE pitcher_id NOT IN (SELECT pitcher_id FROM pitches)")
            db.commit()
        finally:
            db.close()
        try:
            os.replace(temporary, path)
        except PermissionError as exc:
            raise TruthError(f"SQLite を置き換えられません。ほかのアプリで開いていたら閉じてください: {path}") from exc
    finally:
        Path(temporary).unlink(missing_ok=True)
    return [ws.root.name for ws in spaces], skipped
