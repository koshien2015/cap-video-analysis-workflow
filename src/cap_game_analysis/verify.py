"""投球候補が本当に投球かを、投手の足首の上がりと手首の速さで判定する。

投手の後ろから撮ると投げる腕が体に隠れ、手首だけでは取りこぼす。脚を上げる動きと投げた後の跳ねる動きで
足首が大きく上がるので、両方がしきい値を超えたら投球とする。判定の根拠を残し、しきい値の近くは要確認にする。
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
    """手首が最も速かったフレーム（リリースとは限らない。リリースは keyframes で求める）"""
    observed_rate: float
    ankle_lift: float | None = None
    """足首が最も上がった高さ（区間の中央値の位置から、胴長 S）"""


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


def ankle_lift(track: PoseTrack) -> float | None:
    """左右の足首それぞれで、区間の中央値の高さから最も上がった量（S）を出し、大きい方を返す。"""
    scale = torso_length(track.samples, MIN_SCORE)
    if scale is None or scale <= 0:
        return None
    best = None
    for name in ("left_ankle", "right_ankle"):
        ys = [p[1] for s in track.samples if (p := joint(s.person, name, MIN_SCORE)) is not None]
        if len(ys) < 5:
            continue
        # 画像の y は下向きなので、中央値から最小値を引くと上がった量になる
        lift = (float(np.median(ys)) - float(min(ys))) / scale
        best = lift if best is None else max(best, lift)
    return best


def _closeness(value: float, threshold: float, band: float) -> float:
    """しきい値に対する比の、しきい値からの離れ具合（0 でしきい値ちょうど）。"""
    return (value / threshold - 1.0) / max(band, 1e-6)


def verify(track: PoseTrack | None, config: VerifyConfig) -> Verdict:
    if track is None or not track.samples:
        return Verdict(False, 0.0, True, ("投手を割り当てられなかった",), None, None, 0.0)
    observed = track.observed_rate
    speed, frame = peak_wrist_speed(track)
    lift = ankle_lift(track)
    reasons = []
    if observed < config.min_observed_rate:
        reasons.append(f"投手の観測率が低い（{observed:.0%}）")
    if speed is None or lift is None:
        reasons.append("胴長・手首・足首のどれかが取れず、判定できない")
        return Verdict(False, 0.0, True, tuple(reasons), speed and round(speed, 3), frame, observed,
                       lift and round(lift, 3))
    margins = {
        "足首の上がり": (_closeness(lift, config.min_ankle_lift, config.review_band), lift, config.min_ankle_lift, "S"),
        "手首の最高速度": (_closeness(speed, config.min_wrist_speed, config.review_band), speed,
                       config.min_wrist_speed, "S/秒"),
    }
    is_pitch = all(m[0] >= 0 for m in margins.values()) and observed >= config.min_observed_rate
    # 投球なら一番しきい値に近い特徴、投球でないなら一番下回った特徴で確からしさを決める（しきい値ちょうどで 0.5）
    deciding = min(m[0] for m in margins.values()) if is_pitch else -min(m[0] for m in margins.values())
    confidence = float(1 / (1 + np.exp(-2 * abs(deciding))))
    for name, (margin, value, threshold, unit) in margins.items():
        if abs(margin) < 1.0:
            reasons.append(f"{name} {value:.2f} {unit} がしきい値 {threshold} の近く")
    return Verdict(is_pitch, round(confidence, 3), bool(reasons), tuple(reasons), round(speed, 3), frame, observed,
                   round(lift, 3))
