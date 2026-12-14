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
WRIST_SCORE = 0.5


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


def _filtered_positions(track: PoseTrack, name: str) -> list[tuple[int, float, np.ndarray] | None]:
    """手首の位置に3フレームの中央値をかける。1フレームだけ飛んで戻る点を消す。"""
    raw = [(s.frame_index, s.timestamp, joint(s.person, name, WRIST_SCORE)) for s in track.samples]
    result: list[tuple[int, float, np.ndarray] | None] = [None] * len(raw)
    for k in range(1, len(raw) - 1):
        trio = raw[k - 1:k + 2]
        if any(p is None for _, _, p in trio) or trio[2][0] - trio[0][0] != 2:
            continue
        result[k] = (raw[k][0], raw[k][1], np.median(np.stack([p for _, _, p in trio]), axis=0))
    return result


def wrist_speeds(track: PoseTrack, name: str, scale: float) -> list[tuple[int, float] | None]:
    """隣り合うフレームの手首の速さ（S/秒）。どちらかが欠けたり番号が飛んだりしたら None。"""
    positions = _filtered_positions(track, name)
    result: list[tuple[int, float] | None] = []
    for a, b in zip(positions, positions[1:]):
        if a is None or b is None or b[0] - a[0] != 1 or b[1] <= a[1]:
            result.append(None)
        else:
            result.append((b[0], float(np.linalg.norm(b[2] - a[2])) / scale / (b[1] - a[1])))
    return result


def peak_wrist_speed(track: PoseTrack) -> tuple[float | None, int | None]:
    """位置の中央値から出した速さの、連続する3つの中央値の最大。

    1フレームだけ飛んで戻る点は位置の中央値で、飛んだまま戻らない点（左右の取り違えなど）は速さの中央値で消す。
    """
    scale = torso_length(track.samples, MIN_SCORE)
    if scale is None or scale <= 0:
        return None, None
    best: tuple[float, int] | None = None
    for name in ("left_wrist", "right_wrist"):
        speeds = wrist_speeds(track, name, scale)
        for k in range(1, len(speeds) - 1):
            trio = speeds[k - 1:k + 2]
            if any(v is None for v in trio):
                continue
            value = float(np.median([v[1] for v in trio]))
            if best is None or value > best[0]:
                best = (value, trio[1][0])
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
