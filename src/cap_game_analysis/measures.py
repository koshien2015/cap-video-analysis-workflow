"""measures.sqlite: 1球ずつの、時間のかかる計算の結果を残す。

骨格、軌道、リリース、位置の設定、プログラムのどれかが変わった球だけを計算し直す。結果や球種には左右されない。
消しても、次に要るときに全部を計算し直すだけで、ほかに失うものは無い。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from functools import cache, cached_property
from pathlib import Path
from typing import Any

import numpy as np

from .camera import Camera
from .course import SWEEP_FRACTION, batter_side
from .course_rows import NO_BATTER, frame_size, marks_of, measure_row, setup_of
from .evaluate import read_events
from .features import Metric, measure_features
from .inputs import all_points, inputs_path, load_inputs
from .keyframes import home_direction
from .pitches import Pitch, Throw, game_config, iter_throws, read_pitch
from .posetrack import PoseTrack, from_pose_json
from .trajectory import Spot, estimate
from .workspace import Workspace, read_json

FILE = "measures.sqlite"
SCHEMA = """CREATE TABLE IF NOT EXISTS measures (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL, value TEXT NOT NULL,
  PRIMARY KEY (game_id, pitch_id, kind)
)"""
"""source は、計算に使ったものが1つでも変われば変わる値。カメラのように映像で1つの値は、pitch_id が空"""
WAIT_SEC = 30
BEFORE_SEC, AFTER_SEC, SKELETON_HZ = 1.0, 0.6, 30
MIN_SCORE = 0.3


@dataclass(frozen=True)
class Body:
    """投手の骨格から分かること。"""

    release: int | None
    hand: str | None
    fps: float
    reason: str | None
    """フォームを測れない理由"""
    metrics: list[Metric]
    skeleton: list[list]
    """リリースからの秒でそろえた、17点の画面上の位置。見えない点は null"""


@dataclass(frozen=True)
class Flight:
    """キャップの位置と打者の骨格から分かること。位置は m。"""

    course: tuple[float, float] | None
    extended: bool
    bounced: bool
    zone: tuple[float, float] | None
    in_zone: bool | None
    side: str | None
    spots: list[Spot]
    delivery: list[tuple[str, float, float | None]]
    """名前、値、リリースを1フレームずらしたときに変わる大きさ"""


@cache
def _program() -> str:
    """計算に使うプログラムが変われば変わる値。どのファイルが効くかは選ばない。選び漏らすと、古い値が残る。"""
    found = hashlib.sha256(np.__version__.encode())
    for path in sorted(Path(__file__).parent.glob("*.py")):
        found.update(path.name.encode() + path.read_bytes())
    return found.hexdigest()


def _stamp(path: Path) -> list | None:
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return [stat.st_size, stat.st_mtime_ns]


def _skeleton(track: PoseTrack, release: int, fps: float) -> list[list]:
    step = max(1, round(fps / SKELETON_HZ))
    frames = []
    for s in track.samples:
        at = (s.frame_index - release) / fps
        if (s.frame_index - release) % step or not -BEFORE_SEC <= at <= AFTER_SEC:
            continue
        joints = [None] * 17 if s.person is None else [
            None if score < MIN_SCORE or np.isnan(p).any() else [round(float(p[0])), round(float(p[1]))]
            for p, score in zip(s.person.keypoints, s.person.scores)]
        frames.append([round(at, 3), joints])
    return frames


class Measures:
    """1本の映像の分。残してある値を使い、無いか古ければ計算する。"""

    def __init__(self, ws: Workspace):
        self.ws, self._path = ws, inputs_path(ws).with_name(FILE)
        self._kept = _load(self._path, ws.root.name)
        self._fresh: dict[tuple[str, str], tuple[str, str]] = {}
        """今回計算した分"""
        self._read: Pitch | None = None

    @cached_property
    def _shared(self) -> tuple[float, int | None]:
        return read_events(self.ws)["fps"], home_direction(game_config(self.ws).roles)

    @cached_property
    def _marks(self):
        return marks_of(self.ws), frame_size(self.ws)

    @cached_property
    def _caps(self):
        return all_points(self.ws), load_inputs(self.ws).bounces

    @cached_property
    def camera(self) -> Camera:
        marks, size = self._marks
        found = self._value("", "camera", [asdict(marks), size], lambda: asdict(setup_of(self.ws, *self._marks).camera))
        return Camera(**{k: tuple(v) if isinstance(v, list) else v for k, v in found.items()})

    @cached_property
    def _setup(self):
        return setup_of(self.ws, *self._marks, self.camera)

    def _value(self, pitch: str, kind: str, source: list, compute: Callable[[], Any]) -> Any:
        own = hashlib.sha256(json.dumps([_program(), source], sort_keys=True).encode()).hexdigest()
        kept = self._kept.get((pitch, kind))
        if kept is None or kept[0] != own:
            # 計算した直後も、残した値を読むときも、同じ形にする
            kept = own, json.dumps(compute(), ensure_ascii=False, separators=(",", ":"))
            self._kept[pitch, kind] = self._fresh[pitch, kind] = kept
        return json.loads(kept[1])

    def _pitch(self, throw: Throw) -> Pitch:
        """骨格は大きいので、計算するときだけ、1球分だけを持つ。"""
        if self._read is None or self._read.pitch_id != throw.pitch_id:
            self._read = read_pitch(self.ws, throw, *self._shared)
        return self._read

    def _body_source(self, throw: Throw) -> list:
        return [_stamp(self.ws.pitch_dir(throw.pitch_id) / "pitcher.pose.json"), throw.fix, *self._shared]

    def body(self, throw: Throw) -> Body:
        def compute() -> dict:
            pitch, fps = self._pitch(throw), self._shared[0]
            release, hand = pitch.release.frame, pitch.release.throwing_hand
            found = measure_features(pitch.track, release, hand, fps)
            return asdict(Body(release, hand, pitch.fps, found.form.reason, found.metrics,
                               [] if release is None else _skeleton(pitch.track, release, pitch.fps)))

        value = self._value(throw.pitch_id, "body", self._body_source(throw), compute)
        return Body(**{**value, "metrics": [Metric(**m) for m in value["metrics"]]})

    def side(self, pitch_id: str) -> str | None:
        """映像から見た打者の左右。marks がある映像だけに使う。"""
        path, (marks, size) = self.ws.pitch_dir(pitch_id) / "batter.pose.json", self._marks

        def compute() -> str | None:
            pose = read_json(path)
            return batter_side(from_pose_json(pose), marks, size[0]) if pose else None

        return self._value(pitch_id, "side", [_stamp(path), marks.plate, size[0]], compute)

    def flight(self, throw: Throw) -> Flight:
        """marks があり、リリースが分かる球だけに使う。"""
        (marks, size), pid = self._marks, throw.pitch_id
        points, bounce = (found.get(pid) for found in self._caps)
        points = points or {}

        def compute() -> dict:
            pitch, setup = self._pitch(throw), self._setup
            row = measure_row(setup, pitch)
            zone, delivery = row["zone"], []
            for name, value in row["values"][SWEEP_FRACTION].items():
                if value is not None:
                    moved = [abs(m[name] - value) for m in row["moved"] if m[name] is not None]
                    delivery.append((name, value, max(moved, default=None)))
            return asdict(Flight(
                row["courses"][0], row["extended"], row["bounced"], zone and (zone.bottom, zone.top),
                None if row["in_zone"] is None else bool(row["in_zone"]), None if row["side"] == NO_BATTER else row["side"],
                estimate(points, pitch.release.frame, pitch.fps, setup.camera, marks, bounce), delivery))

        source = [*self._body_source(throw), _stamp(self.ws.pitch_dir(pid) / "batter.pose.json"),
                  asdict(marks), size, sorted(points.items()), bounce]
        value = self._value(pid, "flight", source, compute)
        return Flight(**{**value, "spots": [Spot(**s) for s in value["spots"]]})

    def save(self) -> None:
        if self._fresh:
            _save(self._path, self.ws, self._fresh)
            self._fresh = {}


def _open(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=WAIT_SEC)
    try:
        db.execute(SCHEMA)
    except BaseException:
        db.close()
        raise
    return db


def _load(path: Path, game: str) -> dict[tuple[str, str], tuple[str, str]]:
    try:
        with closing(_open(path)) as db:
            return {(pid, kind): (source, value) for pid, kind, source, value in
                    db.execute("SELECT pitch_id, kind, source, value FROM measures WHERE game_id = ?", (game,))}
    except sqlite3.OperationalError:
        return {}  # ほかで使っているだけなら、残っている値は消さずに、今回だけ計算する
    except sqlite3.DatabaseError:
        path.unlink(missing_ok=True)  # 壊れていれば作り直す。元のデータは別にある
        return {}


def _save(path: Path, ws: Workspace, fresh: dict[tuple[str, str], tuple[str, str]]) -> None:
    try:
        with closing(_open(path)) as db, db:
            db.executemany("INSERT OR REPLACE INTO measures VALUES (?,?,?,?,?)",
                           ((ws.root.name, *key, *kept) for key, kept in fresh.items()))
            for (game,) in db.execute("SELECT DISTINCT game_id FROM measures").fetchall():
                if not (ws.root.parent / game).is_dir():
                    db.execute("DELETE FROM measures WHERE game_id = ?", (game,))
    except sqlite3.OperationalError:
        pass  # 残せなくても結果は正しい。次にもう一度計算する


@contextmanager
def measures(ws: Workspace) -> Iterator[Measures]:
    own = Measures(ws)
    yield own
    own.save()


def prepare(ws: Workspace) -> None:
    """解析の続きで先に計算しておき、画面では待たせない。"""
    with measures(ws) as own:
        marked = game_config(ws).marks is not None
        for throw in iter_throws(ws):
            if own.body(throw).release is not None and marked:
                own.flight(throw)
