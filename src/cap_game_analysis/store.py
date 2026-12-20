"""試合ごとの作業フォルダを、集計用の SQLite 1つにまとめる。

元のデータは作業フォルダの骨格と入力 CSV で、SQLite はそこから毎回作り直す。表を直しても移行は要らない。
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

from .evaluate import TruthError, read_events
from .features import measure_features
from .pitches import game_config, iter_pitches
from .workspace import Workspace

SCHEMA = """
CREATE TABLE games (
  game_id TEXT PRIMARY KEY, video_id TEXT, played_on TEXT, venue TEXT, camera_view TEXT NOT NULL, fps REAL NOT NULL
);
CREATE TABLE pitchers (pitcher_id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE pitches (
  pitch_key TEXT PRIMARY KEY, game_id TEXT NOT NULL REFERENCES games, pitcher_id TEXT NOT NULL REFERENCES pitchers,
  pitch_id TEXT NOT NULL, seq INTEGER NOT NULL, pitch_type TEXT, outcome TEXT, outcome_group TEXT NOT NULL,
  release_sec REAL, throwing_hand TEXT, note TEXT, UNIQUE (game_id, pitch_id)
);
CREATE TABLE metrics (
  pitch_key TEXT NOT NULL REFERENCES pitches, metric TEXT NOT NULL, at_sec REAL, value REAL NOT NULL,
  release_error REAL, version TEXT NOT NULL
);
CREATE UNIQUE INDEX metrics_key ON metrics (pitch_key, metric, ifnull(at_sec, 1));
"""
"""metrics の at_sec はリリースからの秒。1球に1つの値は NULL。
release_error は、リリースを1フレームずらしたときに値が変わる大きさ。"""


def _add_game(db: sqlite3.Connection, ws: Workspace) -> None:
    game, config, data = ws.root.name, game_config(ws), read_events(ws)
    people = {s.name: s.person or f"{game}_{s.name}" for s in config.pitchers}
    db.execute("INSERT INTO games VALUES (?,?,?,?,?,?)", (
        game, data.get("video_id"), config.game.played_on or None, config.game.venue or None,
        config.camera_view, data["fps"]))
    order: dict[str, int] = {}
    for pitch in iter_pitches(ws):
        pid, name = pitch.pitch_id, pitch.pitcher
        pitcher = people.get(name, f"{game}_{name}")
        order[pitcher] = order.get(pitcher, 0) + 1
        key = f"{game}/{pid}"
        release, hand = pitch.release.frame, pitch.release.throwing_hand
        features = measure_features(pitch.track, release, hand, data["fps"])
        db.execute("INSERT OR IGNORE INTO pitchers VALUES (?,?)", (pitcher, name))
        db.execute("INSERT INTO pitches VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            key, game, pitcher, pid, order[pitcher], pitch.pitch_type or None, pitch.outcome or None, pitch.group,
            None if release is None else release / data["fps"], hand,
            "・".join(v for v in (features.form.reason, pitch.memo) if v) or None))
        db.executemany("INSERT INTO metrics VALUES (?,?,?,?,?,?)", (
            (key, m.name, m.at_sec, m.value, m.release_error, m.version) for m in features.metrics
        ))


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
                try:
                    _add_game(db, ws)
                except TruthError as exc:
                    raise TruthError(f"{ws.root.name}: {exc}") from exc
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
