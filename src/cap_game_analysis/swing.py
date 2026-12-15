"""打者が振ったかを、リリース後の手首の動き（pose.json）だけから推定する。

打者がいない投球練習では、捕手が打者として割り当てられる。捕手はしゃがんでいるので、脚の伸び具合で見分ける。
投手の足が打者に重なると途中で別の人に切り替わるので、最も長く写っている人の骨格だけを使う。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

from .posetrack import PoseSample, PoseTrack, joint, torso_length

SWING_VERSION = "swing/0.2"
MIN_SCORE = 0.3
FROM_SEC, UNTIL_SEC = 0.13, 1.0
"""リリースからこの間の動きを見る"""
BEFORE_SEC = 0.33
"""立っているかと胴長を見るために、リリースの前からさかのぼる長さ"""
SPAN_SEC = 0.2
"""この時間の間に手がどれだけ動いたかを測る"""
MIN_SAMPLES = 20
STANDING_LEG = 0.8
"""腰から足首までの高さ（胴長 S）。立った打者は1.0以上、しゃがんだ捕手は0.6以下だった（C1516・C1517）"""
MIN_SWING_MOVE = 1.1
"""C1516・C1517 の正解（51球）で決めた値。0.8 では、見送った後にバットを下ろす動きを拾った"""
REVIEW_BAND = 0.2

SIDES = ("left", "right")


@dataclass(frozen=True)
class Swing:
    batter_present: bool | None
    swung: bool | None
    """None は判定できない（打者がいない場合を含む）"""
    needs_review: bool
    reason: str | None
    hand_move: float | None = None
    """SPAN_SEC の間に手が動いた最大の距離（胴長 S）"""
    move_frame: int | None = None
    leg_length: float | None = None


def _center(sample: PoseSample, part: str) -> np.ndarray | None:
    points = [joint(sample.person, f"{side}_{part}", MIN_SCORE) for side in SIDES]
    return None if any(p is None for p in points) else (points[0] + points[1]) / 2


def _hands(samples: list[PoseSample], scale: float) -> dict[int, np.ndarray]:
    """腰の中点から見た手の位置。片方の手首が隠れたら見えている方を使い、3フレームの中央値で外れた点を消す。"""
    raw = {}
    for s in samples:
        hip = _center(s, "hip")
        wrists = [p for side in SIDES if (p := joint(s.person, f"{side}_wrist", MIN_SCORE)) is not None]
        if hip is not None and wrists:
            raw[s.frame_index] = (np.mean(wrists, axis=0) - hip) / scale
    return {f: np.median([raw[f - 1], raw[f], raw[f + 1]], axis=0) for f in raw if f - 1 in raw and f + 1 in raw}


def _leg_length(samples: list[PoseSample], scale: float) -> float | None:
    legs = [(ankle - hip)[1] / scale for s in samples
            if (hip := _center(s, "hip")) is not None and (ankle := _center(s, "ankle")) is not None]
    return float(np.median(legs)) if legs else None


def _largest_move(hands: dict[int, np.ndarray], first: int, span: int) -> tuple[float, int] | None:
    moves = [(float(np.linalg.norm(hands[f] - hands[g])), f)
             for f in hands if f >= first for g in range(max(first, f - span), f) if g in hands]
    return max(moves) if moves else None


def judge_swing(track: PoseTrack | None, release: int | None) -> Swing:
    def unknown(reason: str) -> Swing:
        return Swing(None, None, True, reason)

    if track is None or len(track.samples) < 2:
        return unknown("打者の骨格が無い")
    if release is None:
        return unknown("リリースが決まらない")
    first, last = track.samples[0], track.samples[-1]
    seconds = last.timestamp - first.timestamp
    if seconds <= 0:
        return unknown("時刻が取れない")
    fps = (last.frame_index - first.frame_index) / seconds
    window = [s for s in track.samples if s.person is not None
              and release - BEFORE_SEC * fps <= s.frame_index <= release + UNTIL_SEC * fps]
    if not window:
        return unknown("リリースの前後に打者が写っていない")
    main_id = Counter(s.track_id for s in window).most_common(1)[0][0]
    samples = [s for s in window if s.track_id == main_id]
    if len(samples) < MIN_SAMPLES * fps / 30:
        return unknown("同じ人が続けて写っている時間が短い")
    scale = torso_length(samples, MIN_SCORE)
    leg = _leg_length(samples, scale) if scale else None
    if leg is None:
        return unknown("打者の胴か脚が取れない")
    leg = round(leg, 3)
    if leg < STANDING_LEG:
        return Swing(False, None, False, "しゃがんでいるので捕手とみなした", leg_length=leg)
    best = _largest_move(_hands(samples, scale), release + round(FROM_SEC * fps), max(1, round(SPAN_SEC * fps)))
    if best is None:
        return Swing(True, None, True, "手首が取れない", leg_length=leg)
    move, frame = best
    near = abs(move / MIN_SWING_MOVE - 1) <= REVIEW_BAND
    return Swing(True, move >= MIN_SWING_MOVE, near, "手の動きがしきい値の近く" if near else None,
                 round(move, 3), frame, leg)
