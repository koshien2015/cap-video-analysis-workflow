"""捕手がキャップを捕ったコマを求める。

軌道が途切れただけでは、捕ったのか見失ったのかを区別できない。捕手の手に届いたかどうかで決める。
決まらない球は何も返さない。規則の決め方と、確かめた結果は docs/superpowers/specs/2026-12-26-catch-speed-design.md。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from .backends import KEYPOINT_NAMES, Person, PoseBackend
from .camera import Camera
from .cap_path import MIN_SCORE, TOLERANCE_PX, Found
from .workspace import Workspace, write_json

CATCH_VERSION = "catch/0.1"
CATCH_FILE = "catch.json"
SEARCH_LAST = 32
"""捕球を探す最後のコマ（リリースから。以下のコマ数は、どれも 30fps の場合）"""
POSE_FIRST, HAND_FIRST = 8, 10
"""捕手を追い始めるコマと、手との距離を見始めるコマ"""
EARLIEST = 14
"""これより早く手に重なったら、手前を通っただけとみなす"""
BEYOND = 2
"""軌道の最後から、曲線をこのコマ数だけ延ばして、手に届くかを見る"""
REACH = 0.03
"""手に届いたとみなす距離（読み取る範囲の幅に対する比）"""
MAX_MISSES = 2
CURVE_POINTS = 8
FINGERS = 0.5
"""手首から指先までの長さ（前腕に対する比）"""
MIN_WRIST, MIN_ANKLE = 0.15, 0.4
MIN_HEIGHT, MAX_JUMP = 0.2, 0.15
"""捕手とみなす枠の高さの下限と、次のコマまでに動く距離の上限（範囲の高さと幅に対する比）"""
SEEDS = 6
ANKLE_M, MAX_BEHIND_M = 0.08, 6.0

Point = tuple[float, float]
View = tuple[int, int, int, int]
Hands = Mapping[int, Sequence[tuple[np.ndarray, np.ndarray]]]
"""コマごとの、手首と指先の位置"""
_ELBOWS_WRISTS = [(KEYPOINT_NAMES.index(f"{s}_elbow"), KEYPOINT_NAMES.index(f"{s}_wrist")) for s in ("left", "right")]
_ANKLES = [KEYPOINT_NAMES.index(f"{s}_ankle") for s in ("left", "right")]


@dataclass(frozen=True)
class Seen:
    offset: int | None
    """捕球のコマ。リリースからのフレーム数"""
    behind_m: float | None
    """捕手の足元が、ベースの前の辺から何m後ろか"""


def _curve(path: Mapping[int, Point]) -> np.ndarray:
    near = sorted(path)[-CURVE_POINTS:]
    return np.polyfit(near, [path[k] for k in near], 2)


def _on(curve: np.ndarray, k: int) -> np.ndarray:
    return curve[0] * k * k + curve[1] * k + curve[2]


def extend(path: Mapping[int, Point], found: Sequence[Found], step: int) -> dict[int, Point]:
    """軌道の最後より後の検出のうち、曲線の続きに乗るものを足す。続けて外れたら止める。"""
    longer = dict(path)
    if not longer:
        return longer
    curve, end, misses = _curve(longer), max(longer), 0
    for k, x, y, score in sorted(f for f in found if f[0] > end):
        k = int(k)
        if score >= MIN_SCORE and np.linalg.norm(_on(curve, k) - (x, y)) <= TOLERANCE_PX * (k - end) / step:
            longer[k] = (x, y)
            curve, end, misses = _curve(longer), k, 0
        elif (misses := misses + 1) >= MAX_MISSES:
            break
    return longer


def _distance(point: np.ndarray, hand: tuple[np.ndarray, np.ndarray]) -> float:
    wrist, tip = hand
    along = tip - wrist
    t = np.clip(np.dot(point - wrist, along) / max(1e-6, float(np.dot(along, along))), 0, 1)
    return float(np.linalg.norm(point - wrist - t * along))


def catch_offset(path: Mapping[int, Point], hands: Hands, width: float, step: int) -> int | None:
    """path と hands の番号は、リリースを 0 としたフレーム数。"""
    if not path:
        return None
    curve, end = _curve(path), max(path)
    for k in sorted(hands):
        if not HAND_FIRST * step <= k <= end + BEYOND * step or not hands[k]:
            continue
        at = np.array(path[k]) if k in path else _on(curve, k)
        if min(_distance(at, hand) for hand in hands[k]) <= REACH * width:
            return end if k < EARLIEST * step else k
    return None


def _center(p: Person) -> np.ndarray:
    return np.array([(p.box[0] + p.box[2]) / 2, (p.box[1] + p.box[3]) / 2])


def follow_catcher(seen: Mapping[int, Sequence[Person]], size: tuple[int, int], height: int) -> dict[int, Person]:
    """size は読み取る範囲の幅と高さ、height は人を探した画像の高さ。"""
    width, tall = size
    # 画像の下端に届く人は、手前にいる投手
    people = {k: [p for p in own if p.box[3] < height - 3 and p.box[3] - p.box[1] > MIN_HEIGHT * tall and _center(p)[0] > width / 4]
              for k, own in sorted(seen.items())}
    seeds = [max(own, key=lambda p: p.box[1]) for own in list(people.values())[:SEEDS] if own]
    if not seeds:
        return {}
    at, found = np.median([_center(p) for p in seeds], axis=0), {}
    for k, own in people.items():
        if own:
            nearest = min(own, key=lambda p: float(np.linalg.norm(_center(p) - at)))
            if np.linalg.norm(_center(nearest) - at) < MAX_JUMP * width:
                found[k], at = nearest, _center(nearest)
    return found


def _hands_of(p: Person) -> list[tuple[np.ndarray, np.ndarray]]:
    points = p.keypoints
    return [(points[w], points[w] + FINGERS * (points[w] - points[e])) for e, w in _ELBOWS_WRISTS if p.scores[w] > MIN_WRIST]


def behind_of(catcher: Mapping[int, Person], camera: Camera, step: int) -> float | None:
    """構えている間の、両足の位置の中央値。keypoints は元の動画の px。"""
    found = [float(camera.at_height(p.keypoints[a], ANKLE_M)[1]) for k, p in catcher.items() if k < EARLIEST * step
             for a in _ANKLES if p.scores[a] > MIN_ANKLE]
    behind = float(np.median(found)) if found else None
    return behind if behind is not None and 0 < behind < MAX_BEHIND_M else None


def observe(frames: Mapping[int, np.ndarray], view: View, path: Mapping[int, Point], fps: float, pose: PoseBackend,
            camera: Camera) -> Seen:
    """frames と path の番号は、リリースを 0 としたフレーム数。"""
    if not path:
        return Seen(None, None)
    x, y, w, h = view
    left, top, step, people = max(0, x - w // 4), max(0, y - h // 3), max(1, round(fps / 30)), {}
    height = 0
    for k in range(POSE_FIRST * step, min(SEARCH_LAST * step, max(path) + BEYOND * step) + 1, step):
        if k in frames:
            image = frames[k][top:y + h + h // 4, left:x + w + w // 4]
            height, people[k] = image.shape[0], pose.infer(image)
    catcher = {k: Person(p.box, p.box_score, p.keypoints + (left, top), p.scores)
               for k, p in follow_catcher(people, (w, h), height).items()}
    return Seen(catch_offset(path, {k: _hands_of(p) for k, p in catcher.items()}, w, step), behind_of(catcher, camera, step))


def write_catches(ws: Workspace, frames: Mapping[str, int], behind: Sequence[float]) -> None:
    """frames は、元の動画の番号。足が隠れると大きく外れるので、距離は映像ごとの中央値を使う。"""
    write_json(ws.reports / CATCH_FILE, {"version": CATCH_VERSION, "behind_m": round(float(np.median(behind)), 2) if behind else None,
                                         "frames": dict(sorted(frames.items()))})
