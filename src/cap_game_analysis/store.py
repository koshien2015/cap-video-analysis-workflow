"""試合ごとの作業フォルダを、集計用の SQLite 1つにまとめる。

元のデータは作業フォルダの骨格と入力 CSV で、SQLite はそこから毎回作り直す。表を直しても移行は要らない。
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .evaluate import TruthError, read_events
from .form import FORM_VERSION, METRICS, measure_form
from .form_report import build_rows, game_config
from .posetrack import from_pose_json
from .series import SERIES_VERSION, STEP_HZ, STEPS, measure_series, summarize
from .workspace import Workspace, read_json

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

SCALARS = (
    ("wrist_height", "投げる手の高さ（リリース時）"),
    ("glove_peak", "投げない手の最高の高さ"),
    ("lean_release", "体の傾き（リリース時）"),
    ("hip_drop", "腰の沈み"),
)


def _scalars(track, release: int | None, hand: str | None, fps: float) -> dict[str, float | None]:
    form = asdict(measure_form(track, release, hand))
    return {**{key: form[key] for key, _, _ in METRICS}, **summarize(measure_series(track, release, hand, fps))}


def _metric_rows(key: str, track, release: int | None, hand: str | None, fps: float) -> list[tuple]:
    if release is None:
        return []
    now = _scalars(track, release, hand, fps)
    near = [_scalars(track, release + d, hand, fps) for d in (-1, 1)]
    form_keys, rows = {k for k, _, _ in METRICS}, []
    for name, value in now.items():
        if value is None:
            continue
        moved = [abs(n[name] - value) for n in near if n[name] is not None]
        rows.append((key, name, None, value, max(moved) if moved else None,
                     FORM_VERSION if name in form_keys else SERIES_VERSION))
    for name, values in measure_series(track, release, hand, fps).items():
        rows += [(key, name, round(step / STEP_HZ, 4), float(v), None, SERIES_VERSION)
                 for step, v in zip(STEPS, values) if not np.isnan(v)]
    return rows


def _add_game(db: sqlite3.Connection, ws: Workspace) -> None:
    game, config, data = ws.root.name, game_config(ws), read_events(ws)
    people = {s.name: s.person or f"{game}_{s.name}" for s in config.pitchers}
    db.execute("INSERT INTO games VALUES (?,?,?,?,?,?)", (
        game, data.get("video_id"), config.game.played_on or None, config.game.venue or None,
        config.camera_view, data["fps"]))
    order: dict[str, int] = {}
    for row in build_rows(ws):
        pid, name = row["pitch_id"], row["pitcher"]
        pitcher = people.get(name, f"{game}_{name}")
        order[pitcher] = order.get(pitcher, 0) + 1
        key, release, hand = f"{game}/{pid}", row["release_frame"], row["throwing_hand_estimate"]
        track = from_pose_json(read_json(ws.pitch_dir(pid) / "pitcher.pose.json"))
        db.execute("INSERT OR IGNORE INTO pitchers VALUES (?,?)", (pitcher, name))
        db.execute("INSERT INTO pitches VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            key, game, pitcher, pid, order[pitcher], row["pitch_type"] or None, row["outcome"] or None, row["group"],
            None if release is None else release / data["fps"], hand,
            "・".join(v for v in (row["reason"], row["memo"]) if v) or None))
        db.executemany("INSERT INTO metrics VALUES (?,?,?,?,?,?)", _metric_rows(key, track, release, hand, data["fps"]))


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
