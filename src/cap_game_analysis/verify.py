"""投球候補が本当に投球かを、投手の手首の速さで判定する。

牽制・返球の捕球・歩く動きとの区別は完全ではない。判定の根拠（最高速度・その時刻・観測率）を残し、
しきい値の近くは要確認にする。しきい値は仮の値で、実動画の正解データで調整する。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import VerifyConfig
from .posetrack import PoseTrack, joint, torso_length

MIN_SCORE = 0.3


@dataclass(frozen=True)
class Verdict:
    is_pitch: bool
    confidence: float
    needs_review: bool
    reasons: tuple[str, ...]
    peak_wrist_speed: float | None
    """胴長 S 毎秒"""
    peak_frame: int | None
    """手首が最も速かったフレーム（リリースの候補）"""
    observed_rate: float


def peak_wrist_speed(track: PoseTrack) -> tuple[float | None, int | None]:
    scale = torso_length(track.samples, MIN_SCORE)
    if scale is None or scale <= 0:
        return None, None
    best: tuple[float, int] | None = None
    pairs = zip(track.samples, track.samples[1:])
    for a, b in pairs:
        dt = b.timestamp - a.timestamp
        if dt <= 0 or b.frame_index - a.frame_index != 1:
            continue
        for name in ("left_wrist", "right_wrist"):
            pa, pb = joint(a.person, name, MIN_SCORE), joint(b.person, name, MIN_SCORE)
            if pa is None or pb is None:
                continue
            speed = float(np.linalg.norm(pb - pa)) / scale / dt
            if best is None or speed > best[0]:
                best = (speed, b.frame_index)
    return (best[0], best[1]) if best else (None, None)


def verify(track: PoseTrack | None, config: VerifyConfig) -> Verdict:
    if track is None or not track.samples:
        return Verdict(False, 0.0, True, ("投手を割り当てられなかった",), None, None, 0.0)
    observed = track.observed_rate
    speed, frame = peak_wrist_speed(track)
    reasons = []
    if observed < config.min_observed_rate:
        reasons.append(f"投手の観測率が低い（{observed:.0%}）")
    if speed is None:
        reasons.append("胴長か手首が取れず、手首の速さを測れない")
        return Verdict(False, 0.0, True, tuple(reasons), None, None, observed)
    ratio = speed / config.min_wrist_speed
    is_pitch = ratio >= 1.0 and observed >= config.min_observed_rate
    # しきい値からの離れ具合を 0〜1 にする（しきい値ちょうどで 0.5）
    confidence = float(1 / (1 + np.exp(-(ratio - 1.0) / max(config.review_band, 1e-6) * 2)))
    confidence = confidence if is_pitch else 1 - confidence
    if abs(ratio - 1.0) < config.review_band:
        reasons.append(f"手首の最高速度 {speed:.1f} S/秒 がしきい値 {config.min_wrist_speed} の近く")
    return Verdict(is_pitch, round(confidence, 3), bool(reasons), tuple(reasons), round(speed, 3), frame, observed)
