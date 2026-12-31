"""人物の追跡と、投手・打者の割り当て。

追跡は枠の重なり（IoU）で前のフレームの人とつなぐ簡単な方式。
役割は、試合ごとに指定した範囲（ROI）の中で最も大きく写る人を選び、
一度決めたら同じ追跡 ID が範囲に残るあいだ引き継ぐ。検出された人の並び順は使わない。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from .backends import Box, Person
from .config import Rect, RoleConfig

ROLES = ("pitcher", "batter")


def iou(a: Box, b: Box) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass(frozen=True)
class Track:
    track_id: int
    box: Box
    last_frame: int


@dataclass(frozen=True)
class TrackedPerson:
    track_id: int
    person: Person


@dataclass
class IouTracker:
    """前のフレームの枠と IoU が min_iou 以上なら同じ人とみなす。max_gap フレームまで見失いを許す。"""

    min_iou: float = 0.3
    max_gap: int = 10
    _tracks: list[Track] = field(default_factory=list)
    _next_id: int = 1

    def reset(self) -> None:
        self._tracks = []

    def update(self, frame_index: int, people: Sequence[Person]) -> list[TrackedPerson]:
        alive = [t for t in self._tracks if frame_index - t.last_frame <= self.max_gap]
        pairs = sorted(
            ((iou(t.box, p.box), ti, pi) for ti, t in enumerate(alive) for pi, p in enumerate(people)),
            reverse=True,
        )
        used_tracks: set[int] = set()
        assigned: dict[int, int] = {}
        for score, ti, pi in pairs:
            if score < self.min_iou or ti in used_tracks or pi in assigned:
                continue
            used_tracks.add(ti)
            assigned[pi] = alive[ti].track_id
        result = []
        updated = {t.track_id: t for t in alive}
        for pi, person in enumerate(people):
            track_id = assigned.get(pi)
            if track_id is None:
                track_id = self._next_id
                self._next_id += 1
            updated[track_id] = Track(track_id, person.box, frame_index)
            result.append(TrackedPerson(track_id, person))
        self._tracks = list(updated.values())
        return result


def _in_roi(box: Box, roi: Rect, width: int, height: int) -> bool:
    """足元（枠の下辺の中点）が範囲に入っているか。"""
    x, y, w, h = roi
    fx, fy = (box[0] + box[2]) / 2 / width, box[3] / height
    return x <= fx <= x + w and y <= fy <= y + h


def _height(box: Box) -> float:
    return box[3] - box[1]


@dataclass
class RoleAssigner:
    config: RoleConfig
    width: int
    height: int
    _current: dict[str, int] = field(default_factory=dict)

    def reset(self) -> None:
        self._current = {}

    def _roi(self, role: str) -> Rect | None:
        return self.config.pitcher_roi if role == "pitcher" else self.config.batter_roi

    def _large_enough(self, box: Box) -> bool:
        """縦の映像は高さが長いだけで、人は横と同じ大きさに写るので、短い辺と比べる。"""
        return _height(box) / min(self.width, self.height) >= self.config.min_box_height

    def eligible(self, box: Box) -> bool:
        """どれかの役割に選ばれうる人か（足元が範囲に入り、十分な大きさに写っている）。

        姿勢推定をこの人たちだけに絞る。役割はこの中からしか選ばないので、絞っても結果は変わらない。
        """
        if not self._large_enough(box):
            return False
        return any(roi is not None and _in_roi(box, roi, self.width, self.height)
                   for roi in (self.config.pitcher_roi, self.config.batter_roi))

    def assign(self, tracked: Sequence[TrackedPerson]) -> dict[str, TrackedPerson]:
        """役割ごとに1人を返す。範囲が未指定の役割は割り当てない。"""
        result: dict[str, TrackedPerson] = {}
        taken: set[int] = set()
        for role in ROLES:
            roi = self._roi(role)
            if roi is None:
                continue
            inside = [
                t for t in tracked
                if t.track_id not in taken
                and _in_roi(t.person.box, roi, self.width, self.height)
                and self._large_enough(t.person.box)
            ]
            if not inside:
                continue
            keep = next((t for t in inside if t.track_id == self._current.get(role)), None)
            biggest = max(inside, key=lambda t: _height(t.person.box))
            # 同じ人が範囲に残っていれば引き継ぐ。ただし別の人が 1.5 倍以上大きく写れば乗り換える
            chosen = keep if keep and _height(keep.person.box) * 1.5 >= _height(biggest.person.box) else biggest
            self._current = {**self._current, role: chosen.track_id}
            taken.add(chosen.track_id)
            result[role] = chosen
        return result
