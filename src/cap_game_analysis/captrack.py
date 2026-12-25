"""リリース後のキャップの軌道を、学習モデルを使わずに追う。

固定カメラの背景との差から白っぽい小さな塊を候補にし、手元から奥へ滑らかにつながる列を選ぶ。
キャップは同じ場所に一瞬しか現れないので、その場で揺れる物（顔や服）は候補から除く。
出す座標は画面上の位置（px）で、実際の距離や球速ではない。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import cv2
import numpy as np

from .backends import Person
from .posetrack import joint

CAPTRACK_VERSION = "captrack/0.2"
BEFORE, AFTER, LAST = 25, 45, 18
"""背景を作るために読む前後のフレーム数と、キャップを追う長さ（リリースから）"""
BACKGROUND_STEP = 5
BRIGHTER, MAX_COLOR_SPREAD = 22, 95
"""背景よりこれだけ明るく、RGB の差がこれより小さい（白っぽい）画素を見る"""
LOCAL_BEFORE, LOCAL_AFTER, MAX_LOCAL_HITS = 9, 3, 7
"""前後のこの範囲で、同じ画素が光った回数の上限。広く取ると、後から動いてくる捕手と重なる球を落とす"""
NEAR_FRAMES = 4
"""手元ではぶれて長く写るので、この間は大きい塊も認める"""
MIN_POINTS, MIN_PATH_PX = 4, 70
MAX_SKIP, BEAM = 3, 5
LIMB_PX = 45
BEHIND_HAND_PX = 50
"""投げる手よりこれ以上後ろは投手の体とみなす。正しい軌道は37pxまで、体を拾った列は68px以上だった（C1516・C1517、1920x1080）"""
MAX_ORIGIN_PX = 135
"""最初の2点からリリースの時点へ逆にたどった位置と、投げる手の距離の上限。
正しい軌道は40球中39球で129px以下、誤った列はすべて141px以上だった（C1516・C1517 の正解、1920x1080）"""
SIDES = ("left", "right")
LIMBS = (("shoulder", "elbow"), ("elbow", "wrist"), ("hip", "knee"), ("knee", "ankle"), ("shoulder", "hip"))

Segment = tuple[np.ndarray, np.ndarray]


@dataclass(frozen=True)
class Blob:
    x: float
    y: float
    area: int
    hits: float
    crowd: float
    """周りにある別の前景の量（塊の面積に対する比）。人の一部なら大きい"""


@dataclass(frozen=True)
class CapPoint:
    offset: int
    """リリースからのフレーム数"""
    x: float
    y: float
    area: int


@dataclass(frozen=True)
class CapTrack:
    points: tuple[CapPoint, ...]
    score: float
    runner_up: float
    """重ならない別の列のうち、最も良いものの点。score に近ければ疑わしい"""


@dataclass(frozen=True)
class _Path:
    score: float
    velocity: np.ndarray | None
    blobs: tuple[Blob, ...]
    offsets: tuple[int, ...]


def foreground(frames: Mapping[int, np.ndarray]) -> dict[int, np.ndarray]:
    keys = sorted(frames)
    background = np.median(np.stack([frames[k] for k in keys[::BACKGROUND_STEP]]), axis=0).min(axis=2).astype(np.int16)
    masks = {}
    for k in keys:
        b, g, r = cv2.split(frames[k])
        low, high = cv2.min(cv2.min(b, g), r), cv2.max(cv2.max(b, g), r)
        masks[k] = ((low.astype(np.int16) - background > BRIGHTER) & (high - low < MAX_COLOR_SPREAD)).astype(np.uint8)
    return masks


def blobs(masks: Mapping[int, np.ndarray], offset: int) -> list[Blob]:
    mask = masks[offset]
    hits = np.sum([masks[j] for j in range(offset - LOCAL_BEFORE, offset + LOCAL_AFTER + 1) if j in masks],
                  axis=0, dtype=np.int16)
    count, labels, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=8)
    near = offset <= NEAR_FRAMES
    max_area, max_side = (4000, 220) if near else (900, 90)
    result = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not 5 <= area <= max_area or max(w, h) > max_side or (not near and area < 0.2 * w * h):
            continue
        box = np.s_[y:y + h, x:x + w]
        local = float(np.median(hits[box][labels[box] == i]))
        around = int(mask[max(0, y - 12):y + h + 12, max(0, x - 12):x + w + 12].sum()) - area
        if local <= MAX_LOCAL_HITS and around <= 1.5 * area + 15:
            result.append(Blob(float(centers[i][0]), float(centers[i][1]), area, local, around / area))
    return result


def _limbs(person: Person | None) -> list[Segment]:
    result = []
    for side in SIDES:
        for a, b in LIMBS:
            p, q = joint(person, f"{side}_{a}", 0.2), joint(person, f"{side}_{b}", 0.2)
            if p is not None and q is not None:
                # 手先と足先は骨格の点より先にあるので伸ばす
                result.append((p, q + (q - p) * 0.45 if b in ("wrist", "ankle") else q))
    return result


def _distance(point: np.ndarray, segment: Segment) -> float:
    a, b = segment
    d = b - a
    t = float(np.clip(np.dot(point - a, d) / (np.dot(d, d) + 1e-6), 0, 1))
    return float(np.linalg.norm(point - a - t * d))


def _plausible(blob: Blob, offset: int, hand: np.ndarray, direction: int, pitcher: Person | None, batter_box) -> bool:
    """打者の周辺にあり、投手の体ではない。"""
    x1, y1, x2, y2 = batter_box
    height, center = y2 - y1, (x1 + x2) / 2
    if not y1 - 0.8 * height < blob.y < y2 - 0.12 * height:
        return False
    if offset >= 3 and abs(blob.x - center) > 1.9 * height:
        return False
    if direction * (blob.x - hand[0]) < -BEHIND_HAND_PX:
        return False
    point = np.array([blob.x, blob.y])
    return offset < 2 or all(_distance(point, limb) > LIMB_PX for limb in _limbs(pitcher))


def _extend(path: _Path, blob: Blob, offset: int, quality: float, hand: np.ndarray) -> _Path | None:
    last, gap = path.blobs[-1], offset - path.offsets[-1]
    velocity = np.array([blob.x - last.x, blob.y - last.y]) / gap
    speed = float(np.linalg.norm(velocity))
    if path.velocity is None:
        origin = np.array([last.x, last.y]) - velocity * path.offsets[-1]
        if not 2 <= speed <= 190 or np.linalg.norm(origin - hand) > MAX_ORIGIN_PX:
            return None
        cost = 0.2
    else:
        before = float(np.linalg.norm(path.velocity))
        change = float(np.linalg.norm(velocity - path.velocity))
        # 奥へ進むほど、画面上の動きは遅くなる
        if speed > before * 1.25 + 4 or change > 0.5 * before + 4:
            return None
        cost = change / (0.35 * before + 4)
    cost += 0.3 * abs(float(np.log(blob.area / last.area)))
    return _Path(path.score + quality - 0.6 * cost - 0.3 * (gap - 1), velocity,
                 path.blobs + (blob,), path.offsets + (offset,))


def _long_enough(path: _Path) -> bool:
    points = np.array([(b.x, b.y) for b in path.blobs])
    return len(points) >= MIN_POINTS and float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum()) >= MIN_PATH_PX


def link(candidates: Mapping[int, Sequence[Blob]], hand: np.ndarray) -> CapTrack | None:
    states: dict[tuple[int, int], list[_Path]] = {}
    finished: list[_Path] = []
    for offset in sorted(candidates):
        for i, blob in enumerate(candidates[offset]):
            quality = 1 - 0.05 * max(0.0, blob.hits - 3) - 0.1 * min(blob.crowd, 2)
            paths = []
            if offset <= 5 and np.hypot(blob.x - hand[0], blob.y - hand[1]) < 120 + 110 * offset:
                paths.append(_Path(quality - 0.7 * (offset - 1), None, (blob,), (offset,)))
            for previous in range(offset - MAX_SKIP, offset):
                for j in range(len(candidates.get(previous, ()))):
                    paths += [p for s in states.get((previous, j), ()) if (p := _extend(s, blob, offset, quality, hand))]
            kept = sorted(paths, key=lambda p: -p.score)[:BEAM]
            states[(offset, i)] = kept
            finished += [p for p in kept if _long_enough(p)]
    if not finished:
        return None
    best = max(finished, key=lambda p: p.score)
    used = set(zip(best.offsets, best.blobs))
    others = [p.score for p in finished if len(used & set(zip(p.offsets, p.blobs))) <= 2]
    return CapTrack(
        tuple(CapPoint(o, round(b.x, 1), round(b.y, 1), b.area) for o, b in zip(best.offsets, best.blobs)),
        round(best.score, 2), round(max(others, default=0.0), 2))


def track_cap(frames: Mapping[int, np.ndarray], hand: np.ndarray, direction: int,
              pitchers: Mapping[int, Person | None], batter_box: Sequence[float],
              masks: Mapping[int, np.ndarray] | None = None) -> CapTrack | None:
    """frames と pitchers の番号は、リリースを 0 としたフレーム数。masks は foreground の結果で、渡せば計算を省く。"""
    masks = foreground(frames) if masks is None else masks
    return link({k: [b for b in blobs(masks, k) if _plausible(b, k, hand, direction, pitchers.get(k), batter_box)]
                 for k in range(1, LAST + 1) if k in masks}, hand)


def composite(frames: Mapping[int, np.ndarray], track: CapTrack | None, masks: Mapping[int, np.ndarray] | None = None) -> np.ndarray:
    """リリース後の動きを1枚に重ね、追った点に丸を付けた画像。"""
    masks = foreground(frames) if masks is None else masks
    image = frames[min(8, max(frames))].copy()
    for k in range(1, LAST + 1):
        if k in frames:
            image[masks[k] > 0] = frames[k][masks[k] > 0]
    for p in track.points if track else ():
        cv2.circle(image, (round(p.x), round(p.y)), 9, (0, 0, 255), 2)
    return image
