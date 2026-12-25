"""投手のリリースの候補を、骨格（pose.json）だけから求める。

リリースは「投げる手が体の後ろから打者の方向へ大きく出て、前へ伸び切ったフレーム」とする。
手首の最高速度は、腕を後ろへ引く動きや構えで両手を下ろす動きを拾うので使わない。
位置は腰の中点を原点、打者の方向を +x、上を +y、胴長 S を単位にして扱う。

踏み出し足の着地は出さない。投手の後ろからの映像では足が軸足に隠れ、空中の足を着地と取り違える。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .backends import KEYPOINT_NAMES
from .config import RoleConfig
from .posetrack import PoseTrack, joint, torso_length

KEYFRAMES_VERSION = "keyframes/0.1"
MIN_SCORE = 0.3
SWEEP_SEC = 0.47
"""腕が後ろから前へ出るまでをさかのぼって見る長さ"""
MIN_SWEEP = 0.6
MIN_WRIST_HEIGHT = 0.6
MIN_HANDS_APART = 0.5
"""両手がこれより近いときは、投球でなく構えの動きとみなす"""
EDGE_FRAMES = 2

SIDES = ("left", "right")


@dataclass(frozen=True)
class Release:
    frame: int | None
    confidence: float
    reason: str | None
    """frame が無い理由"""
    throwing_hand: str | None
    """骨格から推定した投げる手。登録情報ではない"""


def home_direction(roles: RoleConfig) -> int | None:
    """投手から見た打者の方向（画像の右なら 1、左なら -1）。範囲の設定から決める。"""
    if roles.pitcher_roi is None or roles.batter_roi is None:
        return None
    gap = (roles.batter_roi[0] + roles.batter_roi[2] / 2) - (roles.pitcher_roi[0] + roles.pitcher_roi[2] / 2)
    return None if abs(gap) < 1e-6 else (1 if gap > 0 else -1)


def _missing(reason: str) -> Release:
    return Release(None, 0.0, reason, None)


def _from_hips(track: PoseTrack, name: str, scale: float, direction: int) -> dict[int, tuple[float, float, float]]:
    """フレーム番号 → (打者方向の位置, 高さ, 信頼度)。"""
    result = {}
    for s in track.samples:
        p = joint(s.person, name, MIN_SCORE)
        hips = [joint(s.person, f"{side}_hip", MIN_SCORE) for side in SIDES]
        if p is None or any(h is None for h in hips):
            continue
        hip = (hips[0] + hips[1]) / 2
        score = float(s.person.scores[KEYPOINT_NAMES.index(name)])
        result[s.frame_index] = (direction * float(p[0] - hip[0]) / scale, float(hip[1] - p[1]) / scale, min(1.0, score))
    return result


def _fps(track: PoseTrack) -> float | None:
    if len(track.samples) < 2:
        return None
    first, last = track.samples[0], track.samples[-1]
    seconds = last.timestamp - first.timestamp
    return (last.frame_index - first.frame_index) / seconds if seconds > 0 else None


def _best_sweep(wrists: dict[str, dict], back_frames: int) -> tuple[float, int, str] | None:
    """(前へ出た量, フレーム, 手) のうち、最も大きく前へ出たもの。"""
    best = None
    for side, other in (SIDES, SIDES[::-1]):
        for frame, (x, y, _) in wrists[side].items():
            behind = [wrists[side][f][0] for f in range(frame - back_frames, frame) if f in wrists[side]]
            if y < MIN_WRIST_HEIGHT or not behind:
                continue
            o = wrists[other].get(frame)
            if o is not None and np.hypot(o[0] - x, o[1] - y) < MIN_HANDS_APART:
                continue
            sweep = x - min(behind)
            if sweep >= MIN_SWEEP and (best is None or sweep > best[0]):
                best = (sweep, frame, side)
    return best


def fixed_release(track: PoseTrack, direction: int | None, frame: int) -> Release:
    """人が直したコマをリリースにする。投げる手は、その直前に打者の方向へ大きく出た方とする。"""
    scale, fps = torso_length(track.samples, MIN_SCORE), _fps(track)
    sweeps = {}
    if direction is not None and scale and fps:
        back = max(1, round(SWEEP_SEC * fps))
        for side in SIDES:
            xs = {f: x for f, (x, _, _) in _from_hips(track, f"{side}_wrist", scale, direction).items()
                  if frame - back <= f <= frame}
            if len(xs) > 1:
                sweeps[side] = xs[max(xs)] - min(xs.values())
    hand = max(sweeps, key=sweeps.__getitem__) if sweeps else find_release(track, direction).throwing_hand
    return Release(frame, 1.0, None, hand)


def find_release(track: PoseTrack | None, direction: int | None) -> Release:
    if track is None or not track.samples:
        return _missing("投手を割り当てられなかった")
    if direction is None:
        return _missing("投手と打者の範囲が無く、打者の方向が決まらない")
    scale, fps = torso_length(track.samples, MIN_SCORE), _fps(track)
    if not scale or not fps:
        return _missing("胴長か時刻が取れない")
    wrists = {side: _from_hips(track, f"{side}_wrist", scale, direction) for side in SIDES}
    best = _best_sweep(wrists, max(1, round(SWEEP_SEC * fps)))
    if best is None:
        return _missing("腕が後ろから前へ出る動きが見つからない")
    sweep, frame, hand = best
    if frame > track.samples[-1].frame_index - EDGE_FRAMES or frame < track.samples[0].frame_index + EDGE_FRAMES:
        return _missing("区間の端で切れている")
    confidence = round(min(1.0, sweep / (2 * MIN_SWEEP)) * wrists[hand][frame][2], 3)
    return Release(frame, confidence, None, hand)
