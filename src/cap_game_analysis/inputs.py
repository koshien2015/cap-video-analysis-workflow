"""人が入力したもの（投球かどうか、結果、球種、リリースの直し、キャップの位置）を inputs.sqlite に置く。

    inputs --workspace analysis-workspace                    # 入力の件数を見る
    inputs --workspace analysis-workspace --export 控え       # 試合ごとの CSV に書き出す
    inputs --workspace analysis-workspace --take-csv c1516   # SQLite の直しを捨てて、CSV を取り込む

inputs.sqlite は原本で、作り直せない。集計用の cap.sqlite とは分ける。
入力のページが CSV を書き出す間は、前に取り込んだときから変わった CSV を、読むたびに取り込む。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .console import tolerate_unprintable
from .course import AUTO_POINTS, BOUNCED, FIELDS, READ_POINTS, Point, read_bounces, read_points
from .evaluate import TruthError, read_release_frames
from .labels import OUTCOME_LABELS, PITCH_TYPES
from .workspace import Workspace

FILE = "inputs.sqlite"
VERSION = 1
SCHEMA = """
CREATE TABLE pitch_truth (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, is_pitch INTEGER, memo TEXT NOT NULL, PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE pitch_results (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, outcome TEXT NOT NULL, pitch_type INTEGER, memo TEXT NOT NULL,
  PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE release_fixes (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, release_frame INTEGER NOT NULL, PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE cap_points (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, frame_index INTEGER NOT NULL, x REAL NOT NULL, y REAL NOT NULL,
  bounced INTEGER NOT NULL, PRIMARY KEY (game_id, pitch_id, frame_index)
);
CREATE TABLE imports (
  game_id TEXT NOT NULL, name TEXT NOT NULL, file_hash TEXT NOT NULL, rows_hash TEXT NOT NULL, imported_at TEXT NOT NULL,
  PRIMARY KEY (game_id, name)
);
"""
"""is_pitch と pitch_type の NULL、outcome の空文字は「まだ選んでいない」。
imports の rows_hash は、取り込んだ直後の表の中身。今の中身と違えば、CSV 以外から直されている。"""

Row = tuple


@dataclass(frozen=True)
class Result:
    outcome: str
    pitch_type: int | None
    memo: str


@dataclass(frozen=True)
class Inputs:
    truth: dict[str, bool | None] | None
    """区間ごとに、人が投球としたか。1つも確認していない試合は None"""
    results: dict[str, Result]
    release_fixes: dict[str, int]
    points: dict[str, dict[int, Point]]
    bounces: dict[str, int]
    """投球 → 床に着いた後の最初のコマ"""


def _truth_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: ((r.get("truth_is_pitch") or "").strip(), r.get("memo") or "") for r in csv.DictReader(f)}
    # missed は候補に入らなかった投球の数で、評価にだけ使う
    return [(pid, int(v) if v in ("0", "1") else None, memo) for pid, (v, memo) in rows.items() if pid != "missed"]


def _result_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: r for r in csv.DictReader(f)}
    result = []
    for pid, row in rows.items():
        kind, outcome = (row.get("pitch_type") or "").strip(), (row["outcome"] or "").strip()
        if outcome and outcome not in OUTCOME_LABELS:
            raise TruthError(f"{pid} の結果が分かりません: {outcome}")
        if kind and not (kind.isdigit() and int(kind) < len(PITCH_TYPES)):
            raise TruthError(f"{pid} の球種が分かりません: {kind}")
        result.append((pid, outcome, int(kind) if kind else None, row.get("memo") or ""))
    return result


def _point_rows(path: Path) -> list[Row]:
    bounces = read_bounces(path)
    return [(pid, frame, x, y, int(pid in bounces and frame >= bounces[pid]))
            for pid, own in read_points(path).items() for frame, (x, y) in own.items()]


@dataclass(frozen=True)
class _Source:
    table: str
    fields: tuple[str, ...]
    """書き出す CSV の列。表の列と同じ順"""
    read: Callable[[Path], list[Row]]


SOURCES = {
    "truth.csv": _Source("pitch_truth", ("pitch_id", "truth_is_pitch", "memo"), _truth_rows),
    "pitch-results.csv": _Source("pitch_results", ("pitch_id", "outcome", "pitch_type", "memo"), _result_rows),
    "release-fixes.csv": _Source("release_fixes", ("pitch_id", "release_frame"), lambda p: list(read_release_frames(p).items())),
    READ_POINTS: _Source("cap_points", (*FIELDS, BOUNCED), _point_rows),
}


def inputs_path(ws: Workspace) -> Path:
    """games の下の試合は全部で1つ。それ以外の場所の試合は、混ざらないようフォルダごとに持つ。"""
    return (ws.root.parent.parent if ws.root.parent.name == "games" else ws.root) / FILE


@contextmanager
def _open(path: Path) -> Iterator[sqlite3.Connection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > VERSION:
            raise TruthError(f"{path} は新しい版で作られています。プログラムを更新してください")
        if version == 0:
            for statement in SCHEMA.split(";"):
                db.execute(statement)
            db.execute(f"PRAGMA user_version = {VERSION}")
        yield db
        db.execute("COMMIT")
    finally:
        # COMMIT していなければ、閉じるときに取り消される
        db.close()


def _rows(db: sqlite3.Connection, table: str, game: str) -> list[Row]:
    return [r[1:] for r in db.execute(f"SELECT * FROM {table} WHERE game_id = ? ORDER BY 2, 3", (game,))]


def _digest(rows: list[Row]) -> str:
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def _import_changed(db: sqlite3.Connection, ws: Workspace, force: bool) -> None:
    game = ws.root.name
    for name, source in SOURCES.items():
        path = ws.reports / name
        if not path.is_file():
            continue
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        last = db.execute("SELECT file_hash, rows_hash FROM imports WHERE game_id = ? AND name = ?", (game, name)).fetchone()
        if last and last[0] == file_hash and not force:
            continue
        current = _rows(db, source.table, game)
        if not force and current and (last is None or last[1] != _digest(current)):
            raise TruthError(f"{path} と {FILE} の両方が直されています。`inputs --export` で見比べ、"
                             f"CSV を使うなら `inputs --take-csv {game}` を、SQLite を使うなら CSV を reports の外へ移してください")
        rows = source.read(path)
        db.execute(f"DELETE FROM {source.table} WHERE game_id = ?", (game,))
        marks = ",".join("?" * (len(source.fields) + 1))
        db.executemany(f"INSERT INTO {source.table} VALUES ({marks})", ((game, *r) for r in rows))
        db.execute("INSERT OR REPLACE INTO imports VALUES (?,?,?,?,?)", (
            game, name, file_hash, _digest(_rows(db, source.table, game)), datetime.now(timezone.utc).isoformat(timespec="seconds")))


def load_inputs(ws: Workspace, force: bool = False) -> Inputs:
    path = inputs_path(ws)
    if not path.is_file() and not any((ws.reports / name).is_file() for name in SOURCES):
        return Inputs(None, {}, {}, {}, {})
    with _open(path) as db:
        _import_changed(db, ws, force)
        truth, results, fixes, caps = (_rows(db, s.table, ws.root.name) for s in SOURCES.values())
    points: dict[str, dict[int, Point]] = {}
    bounces: dict[str, int] = {}
    for pid, frame, x, y, bounced in caps:
        points.setdefault(pid, {})[frame] = (x, y)
        if bounced:
            bounces.setdefault(pid, frame)
    return Inputs({pid: None if v is None else bool(v) for pid, v, _ in truth} or None,
                  {pid: Result(*r) for pid, *r in results}, dict(fixes), points, bounces)


def true_pitch_ids(ws: Workspace, events: list[dict]) -> list[str]:
    """人が投球とした区間。まだ確認していない試合は、判定が投球の区間。"""
    truth = load_inputs(ws).truth
    return [e["pitch_id"] for e in events if (e["is_pitch"] if truth is None else truth.get(e["pitch_id"]))]


def all_points(ws: Workspace) -> dict[str, dict[int, Point]]:
    """人か AI が読んだ球はその位置を、読んでいない球は track-cap がモデルで求めた位置を使う。球の中では混ぜない。"""
    auto = ws.reports / AUTO_POINTS
    return {**(read_points(auto) if auto.is_file() else {}), **load_inputs(ws).points}


def export_inputs(ws: Workspace, folder: Path) -> list[Path]:
    """reports に置けば、そのまま取り込める CSV を書く。"""
    load_inputs(ws)
    written = []
    if not inputs_path(ws).is_file():
        return written
    with _open(inputs_path(ws)) as db:
        for name, source in SOURCES.items():
            if rows := _rows(db, source.table, ws.root.name):
                path = folder / ws.root.name / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("w", encoding="utf-8-sig", newline="") as f:
                    csv.writer(f).writerows([source.fields, *rows])
                written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="inputs", description="人が入力したものを見る、CSV に書き出す")
    p.add_argument("--workspace", type=Path, default=Path("analysis-workspace"), help="games フォルダがある場所")
    p.add_argument("--export", type=Path, metavar="フォルダ", help="試合ごとの CSV を、このフォルダに書き出す")
    p.add_argument("--take-csv", metavar="試合", help="この試合の、SQLite だけにある直しを捨てて、reports の CSV を取り込む")
    args = p.parse_args(argv)
    games = [Workspace(d) for d in sorted((args.workspace / "games").glob("*")) if d.is_dir()]
    try:
        if args.take_csv is not None:
            chosen = [ws for ws in games if ws.root.name == args.take_csv]
            if not chosen:
                raise TruthError(f"試合がありません: {args.take_csv}")
            load_inputs(chosen[0], force=True)
        for ws in games:
            if args.export:
                for path in export_inputs(ws, args.export):
                    print(path)
                continue
            own = load_inputs(ws)
            print(f"{ws.root.name}: 投球 {sum(v is True for v in (own.truth or {}).values())}、結果 {sum(bool(r.outcome) for r in own.results.values())}、"
                  f"球種 {sum(r.pitch_type is not None for r in own.results.values())}、リリースの直し {len(own.release_fixes)}、キャップの位置 {len(own.points)}球")
        return 0
    except TruthError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
