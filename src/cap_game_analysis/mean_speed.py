"""リリースから捕球までの、平均の球速。

スピードガンの表示は初速なので、同じ数値としては扱わない。
"""

from __future__ import annotations

from dataclasses import dataclass

from .catch import CATCH_FILE
from .config import MarksConfig
from .course import HIP_FORWARD_M
from .evaluate import TruthError, read_events
from .inputs import load_inputs
from .labels import OUTCOME_LABELS, SPEED_KMH
from .pitches import game_config
from .workspace import Workspace, read_json

REACH_M = 0.5
"""捕手の足から、捕った手までの距離とみなす値"""
UNCAUGHT = {OUTCOME_LABELS[k] for k in ("foul", "in_play_out", "in_play_hit", "hit_by_pitch")}
"""捕手まで、投げたままでは届かない結果"""


def average_kmh(release: int, catch: int, fps: float, distance_m: float, behind_m: float) -> float | None:
    if catch <= release:
        return None
    kmh = (distance_m - HIP_FORWARD_M + behind_m - REACH_M) / ((catch - release) / fps) * 3.6
    low, high = SPEED_KMH
    return round(kmh, 1) if low <= kmh <= high else None


@dataclass(frozen=True)
class Caught:
    frame: int | None = None
    """元の動画の番号"""
    source: str | None = None
    """auto か human。human で frame が無ければ、人が「捕球なし」とした球"""
    kmh: float | None = None


@dataclass(frozen=True)
class Catches:
    """1本の映像の分。"""

    auto: dict[str, int]
    behind_m: float | None
    fixes: dict[str, int | None]
    bounces: dict[str, int]
    marks: MarksConfig | None

    def of(self, pitch_id: str, release: int | None, fps: float, outcome: str) -> Caught:
        if pitch_id in self.fixes:
            frame, source = self.fixes[pitch_id], "human"
        elif pitch_id in self.auto:
            frame, source = self.auto[pitch_id], "auto"
        else:
            return Caught()
        if outcome in UNCAUGHT:
            return Caught(frame, source) if source == "human" else Caught()
        bounce = self.bounces.get(pitch_id)
        if (frame is None or release is None or self.marks is None or self.behind_m is None
                or (bounce is not None and bounce <= frame)):
            return Caught(frame, source)
        return Caught(frame, source, average_kmh(release, frame, fps, self.marks.distance_m, self.behind_m))


def load_catches(ws: Workspace) -> Catches:
    found, own = read_json(ws.reports / CATCH_FILE) or {}, load_inputs(ws)
    ranges = {e["pitch_id"]: (e["start_frame"], e["end_frame"]) for e in read_events(ws)["events"]}
    for pid, frame in own.catch_fixes.items():
        first, end = ranges.get(pid, (0, 0))
        if frame is not None and not first <= frame < end:
            raise TruthError(f"{pid} の捕球 {frame} が、その球の区間の外にあります")
    return Catches(found.get("frames", {}), found.get("behind_m"), own.catch_fixes, own.bounces, game_config(ws).marks)
