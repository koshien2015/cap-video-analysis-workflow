"""人が入力したもの（投球かどうか、結果、球種、球速、リリースの直し、キャップの位置、打席の区切り、捕球の直し）と動画の場所を inputs.sqlite に置く。

    inputs --workspace analysis-workspace                    # 入力の件数を見る
    inputs --workspace analysis-workspace --export 控え       # 試合ごとの CSV に書き出す
    inputs --workspace analysis-workspace --take-csv c1516   # SQLite の直しを捨てて、CSV を取り込む

inputs.sqlite は原本で、作り直せない。集計用の cap.sqlite とは分ける。
アプリの入力の画面は、ここへ直接書く。入力のページが書き出す CSV は、前に取り込んだときから変わっていれば、読むたびに取り込む。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import astuple, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .console import tolerate_unprintable
from .course import AUTO_POINTS, BOUNCED, FIELDS, READ_POINTS, Point, read_bounces, read_points
from .evaluate import Truth, TruthError, read_release_frames, read_truth
from .labels import OUTCOME_LABELS, PITCH_TYPES, SPEED_KMH
from .workspace import Workspace, read_json

FILE = "inputs.sqlite"
VERSION = 7
"""上げたら、app/shared/inputs.ts の INPUTS_VERSION も合わせる"""
SCHEMAS = {1: """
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
""", 2: """
CREATE TABLE scorebook_games (scorebook_id TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at TEXT NOT NULL);
CREATE TABLE scorebook_links (
  game_id TEXT NOT NULL, from_pitch TEXT NOT NULL, scorebook_id TEXT NOT NULL REFERENCES scorebook_games, half TEXT NOT NULL,
  inning INTEGER NOT NULL, PRIMARY KEY (game_id, from_pitch)
);
""", 3: """
CREATE TABLE pitch_speeds (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, kmh REAL NOT NULL, PRIMARY KEY (game_id, pitch_id)
);
""", 4: """
CREATE TABLE videos (
  game_id TEXT PRIMARY KEY, path TEXT NOT NULL, video_id TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
  duration_sec REAL NOT NULL
);
""", 5: """
CREATE TABLE at_bat_fixes (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, book_order INTEGER, PRIMARY KEY (game_id, pitch_id)
);
""", 6: """
CREATE TABLE matches (match_id INTEGER PRIMARY KEY, name TEXT NOT NULL, played_on TEXT NOT NULL, venue TEXT NOT NULL);
CREATE TABLE match_videos (
  game_id TEXT PRIMARY KEY, match_id INTEGER NOT NULL REFERENCES matches, position INTEGER NOT NULL
);
""", 7: """
CREATE TABLE catch_fixes (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, catch_frame INTEGER, PRIMARY KEY (game_id, pitch_id)
);
"""}
"""版ごとに足す表。前の版の SQLite には、足りない版の分だけを順に足す。"""
"""game_id は映像1本（games の下のフォルダ）。何本かをまとめた試合は matches で、読み書きは matches.py が行う。
is_pitch と pitch_type の NULL、outcome の空文字は「まだ選んでいない」。
at_bat_fixes は打席の最初の球で、book_order はスコアブックのその攻撃の何番目の打席か（0始まり）。NULL は区切りだけを決めたもの。
catch_fixes は人が決めた捕球のコマ。NULL は「捕球なし」で、行が無ければ自動の判定を使う。
pitch_speeds は、球速が分かる球だけ。pitch_results の列にすると、球速の無い CSV を取り込んだときに消える。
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
    speeds: dict[str, float]
    """スピードガンの表示（km/h）。分かる球だけ"""
    at_bats: dict[str, int | None]
    """人が決めた打席の最初の球 → スコアブックの何番目の打席か"""
    catch_fixes: dict[str, int | None]
    """人が決めた捕球のコマ。None は「捕球なし」"""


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


def _speed_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: (r["kmh"] or "").strip() for r in csv.DictReader(f)}
    result, (low, high) = [], SPEED_KMH
    for pid, text in rows.items():
        if not text:
            continue
        try:
            kmh = float(text)
        except ValueError as exc:
            raise TruthError(f"{pid} の球速が数ではありません: {text}") from exc
        if not low <= kmh <= high:
            raise TruthError(f"{pid} の球速 {text} km/h が {low}〜{high} の外にあります")
        result.append((pid, kmh))
    return result


def _at_bat_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: (r["book_order"] or "").strip() for r in csv.DictReader(f)}
    for pid, order in rows.items():
        if order and not order.isdigit():
            raise TruthError(f"{pid} の打席の番号が分かりません: {order}")
    return [(pid, int(order) if order else None) for pid, order in rows.items()]


def _catch_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: (r["catch_frame"] or "").strip() for r in csv.DictReader(f)}
    for pid, frame in rows.items():
        if frame and not frame.isdigit():
            raise TruthError(f"{pid} の捕球のコマが分かりません: {frame}")
    return [(pid, int(frame) if frame else None) for pid, frame in rows.items()]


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
    "pitch-speeds.csv": _Source("pitch_speeds", ("pitch_id", "kmh"), _speed_rows),
    "at-bat-fixes.csv": _Source("at_bat_fixes", ("pitch_id", "book_order"), _at_bat_rows),
    "catch-fixes.csv": _Source("catch_fixes", ("pitch_id", "catch_frame"), _catch_rows),
}


def inputs_path(ws: Workspace) -> Path:
    """games の下の試合は全部で1つ。それ以外の場所の試合は、混ざらないようフォルダごとに持つ。"""
    return (ws.root.parent.parent if ws.root.parent.name == "games" else ws.root) / FILE


@contextmanager
def open_inputs(path: Path) -> Iterator[sqlite3.Connection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        old = db.execute("PRAGMA user_version").fetchone()[0]
        backup = path.with_name(f"{path.stem}.v{old}{path.suffix}")
        if 0 < old < VERSION and not backup.exists():
            with closing(sqlite3.connect(backup)) as copy:
                db.backup(copy)
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > VERSION:
            raise TruthError(f"{path} は新しい版で作られています。プログラムを更新してください")
        for step in range(version + 1, VERSION + 1):
            for statement in SCHEMAS[step].split(";"):
                db.execute(statement)
            db.execute(f"PRAGMA user_version = {step}")
        yield db
        db.execute("COMMIT")
    finally:
        # COMMIT していなければ、閉じるときに取り消される
        db.close()


def _rows(db: sqlite3.Connection, table: str, game: str) -> list[Row]:
    return [r[1:] for r in db.execute(f"SELECT * FROM {table} WHERE game_id = ? ORDER BY 2, 3", (game,))]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
            game, name, file_hash, _digest(_rows(db, source.table, game)), _now()))


def prepare_inputs(ws: Workspace) -> None:
    """アプリが直接読み書きできるように、表を今の版にし、CSV を取り込んでおく。"""
    with open_inputs(inputs_path(ws)) as db:
        _import_changed(db, ws, force=False)


def load_inputs(ws: Workspace, force: bool = False) -> Inputs:
    path = inputs_path(ws)
    if not path.is_file() and not any((ws.reports / name).is_file() for name in SOURCES):
        return Inputs(None, {}, {}, {}, {}, {}, {}, {})
    with open_inputs(path) as db:
        _import_changed(db, ws, force)
        truth, results, fixes, caps, speeds, at_bats, catches = (_rows(db, s.table, ws.root.name) for s in SOURCES.values())
    points: dict[str, dict[int, Point]] = {}
    bounces: dict[str, int] = {}
    for pid, frame, x, y, bounced in caps:
        points.setdefault(pid, {})[frame] = (x, y)
        if bounced:
            bounces.setdefault(pid, frame)
    return Inputs({pid: None if v is None else bool(v) for pid, v, _ in truth} or None,
                  {pid: Result(*r) for pid, *r in results}, dict(fixes), points, bounces, dict(speeds), dict(at_bats), dict(catches))


@dataclass(frozen=True)
class Link:
    """映像の from_pitch から先が、スコアブックのどの回の攻撃に当たるか。"""

    from_pitch: str
    half: str
    """top（表）か bottom（裏）"""
    inning: int
    book: dict
    """scorebook.fetch が受け取った記録"""
    scorebook_id: str = ""


def _forget_batters(db: sqlite3.Connection, game: str, from_pitch: str) -> None:
    """打者の番号は、結び付けた記録の中だけで意味を持つ。区切りは残す。"""
    db.execute("UPDATE at_bat_fixes SET book_order = NULL WHERE game_id = ? AND pitch_id >= ?", (game, from_pitch))


def forget_batters(ws: Workspace, until: str | None) -> None:
    """until の球の手前までの、打者の指定を外す。None なら全部。"""
    with open_inputs(inputs_path(ws)) as db:
        db.execute("UPDATE at_bat_fixes SET book_order = NULL WHERE game_id = ? AND (? IS NULL OR pitch_id < ?)", (ws.root.name, until, until))


def save_link(ws: Workspace, scorebook_id: str, link: Link) -> None:
    with open_inputs(inputs_path(ws)) as db:
        db.execute("INSERT INTO scorebook_games VALUES (?,?,?) ON CONFLICT (scorebook_id) DO UPDATE SET payload = excluded.payload, "
                   "fetched_at = excluded.fetched_at", (scorebook_id, json.dumps(link.book, ensure_ascii=False), _now()))
        same = db.execute("SELECT 1 FROM scorebook_links WHERE (game_id, from_pitch, scorebook_id, half) = (?,?,?,?)",
                          (ws.root.name, link.from_pitch, scorebook_id, link.half)).fetchone()
        if not same:
            _forget_batters(db, ws.root.name, link.from_pitch)
        db.execute("INSERT OR REPLACE INTO scorebook_links VALUES (?,?,?,?,?)", (
            ws.root.name, link.from_pitch, scorebook_id, link.half, link.inning))


def remove_links(ws: Workspace, from_pitch: str | None = None) -> None:
    """from_pitch を渡すと、その球から始まる結び付けだけを外す。"""
    if inputs_path(ws).is_file():
        with open_inputs(inputs_path(ws)) as db:
            _forget_batters(db, ws.root.name, from_pitch or "")
            db.execute("DELETE FROM scorebook_links WHERE game_id = ? AND (? IS NULL OR from_pitch = ?)",
                       (ws.root.name, from_pitch, from_pitch))


def save_at_bat_fixes(ws: Workspace, fixes: dict[str, int | None]) -> None:
    with open_inputs(inputs_path(ws)) as db:
        db.execute("DELETE FROM at_bat_fixes WHERE game_id = ?", (ws.root.name,))
        db.executemany("INSERT INTO at_bat_fixes VALUES (?,?,?)", ((ws.root.name, *f) for f in fixes.items()))


def load_links(ws: Workspace) -> list[Link]:
    if not inputs_path(ws).is_file():
        return []
    with open_inputs(inputs_path(ws)) as db:
        rows = db.execute("SELECT from_pitch, half, inning, payload, scorebook_id FROM scorebook_links JOIN scorebook_games USING (scorebook_id) "
                          "WHERE game_id = ? ORDER BY from_pitch", (ws.root.name,)).fetchall()
    return [Link(first, half, inning, json.loads(text), found) for first, half, inning, text, found in rows]


def truth_of(ws: Workspace) -> Truth:
    """投球の検出と判定の評価に使う正解。候補に無かった投球の数とリリースは、CSV にしか無い。"""
    path, labels = ws.reports / "truth.csv", load_inputs(ws).truth
    if labels is None:
        return read_truth(path)
    known = {pid: v for pid, v in labels.items() if v is not None}
    written = read_truth(path) if path.is_file() else None
    return Truth(known, written.release if written else {}, written.missed if written else None, len(labels) - len(known))


@dataclass(frozen=True)
class Video:
    path: str
    video_id: str
    """video.fingerprint の値。場所が変わっても、同じ動画だと分かる"""
    width: int
    height: int
    duration_sec: float


def save_video(ws: Workspace, video: Video) -> None:
    with open_inputs(inputs_path(ws)) as db:
        db.execute("INSERT OR REPLACE INTO videos VALUES (?,?,?,?,?,?)", (ws.root.name, *astuple(video)))


def load_video(ws: Workspace) -> Video | None:
    """登録した動画。コマンドで解析した試合は、そのとき使った動画。"""
    if inputs_path(ws).is_file():
        with open_inputs(inputs_path(ws)) as db:
            row = db.execute("SELECT * FROM videos WHERE game_id = ?", (ws.root.name,)).fetchone()
        if row:
            return Video(*row[1:])
    used = (read_json(ws.reports / "summary.json") or {}).get("video") or {}
    if not {"path", "id", "width", "height", "frames", "fps"} <= used.keys():
        return None
    # コマンドはリポジトリのルートで動かすので、短い場所はそこから数える
    path = (inputs_path(ws).parent.parent / used["path"]).resolve()
    return Video(str(path), used["id"], used["width"], used["height"], round(used["frames"] / used["fps"], 3))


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
    with open_inputs(inputs_path(ws)) as db:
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
                  f"球種 {sum(r.pitch_type is not None for r in own.results.values())}、球速 {len(own.speeds)}、リリースの直し {len(own.release_fixes)}、"
                  f"キャップの位置 {len(own.points)}球、打席の直し {len(own.at_bats)}、捕球の直し {len(own.catch_fixes)}")
        return 0
    except TruthError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
