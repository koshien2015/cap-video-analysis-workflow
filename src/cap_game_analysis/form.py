"""投手のフォームの数値を、リリースまでの1秒の骨格から出す。

計算の方法は scoresheet-node の PR #104（logic/poseAnalysis）と同じにしている。違うのは区間だけで、
PR #104 は区間全体を使うため投球後の歩きまで入るが、ここではリリース前の1秒に絞る。
長さの単位は胴長 S（肩の中点から腰の中点までの、区間での中央値）。

肘と膝の角度は出さない。30fps ではリリースが1フレームずれると、球ごとのばらつきと同じくらい変わる。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .posetrack import PoseTrack, joint

FORM_VERSION = "form/0.1"
WINDOW_SEC = 1.0
MIN_SCORE = 0.5
MAX_GAP_FRAMES = 3
SMOOTHING_WINDOW, SMOOTHING_ORDER = 9, 2
MIN_OBSERVED_RATE = 0.8

# (CSV の列, 表示, 説明)
METRICS = (
    ("wrist_height", "リリース時の手首の高さ", "腰の中点から上へどれだけ離れているか。横から投げると小さい"),
    ("hip_drop", "腰の沈み", "リリース前の1秒で腰が下がった量。負なら上がっている"),
    ("head_range_x", "頭の移動（横）", "リリース前の1秒で、画面の横方向に動いた幅"),
    ("head_range_y", "頭の移動（上下）", "リリース前の1秒で、上下に動いた幅"),
)


@dataclass(frozen=True)
class Form:
    wrist_height: float | None = None
    hip_drop: float | None = None
    head_range_x: float | None = None
    head_range_y: float | None = None
    needs_review: bool = True
    reason: str | None = None


@lru_cache
def _smoother(window: int) -> np.ndarray:
    """窓の値に掛けると、多項式を最小二乗で当てはめた値になる行列。中身は窓の長さだけで決まる。"""
    powers = np.vander(np.arange(window) - window // 2, SMOOTHING_ORDER + 1).astype(float)
    return powers @ np.linalg.pinv(powers)


def _smooth(values: np.ndarray) -> np.ndarray:
    """Savitzky-Golay。両端は、端の窓に当てた多項式で求める。"""
    window = min(SMOOTHING_WINDOW, len(values))
    window -= window % 2 == 0
    if window < 3 or window <= SMOOTHING_ORDER:
        return values
    half, last = window // 2, len(values) - window
    starts = np.clip(np.arange(len(values)) - half, 0, last)
    windows = values[starts[:, None] + np.arange(window)]
    return (_smoother(window)[np.arange(len(values)) - starts] * windows).sum(axis=1)


def _runs(valid: np.ndarray) -> list[tuple[int, int]]:
    """True が続く区間（終わりは含まない）。"""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], valid.astype(int), [0]))))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]


def _joint_track(track: PoseTrack, name: str) -> tuple[np.ndarray, np.ndarray]:
    """(補間して平滑化した座標, 実際に観測できた行)。取れない行は NaN。"""
    times = np.array([s.timestamp for s in track.samples])
    xy = np.full((len(times), 2), np.nan)
    for row, s in enumerate(track.samples):
        point = joint(s.person, name, MIN_SCORE)
        if point is not None:
            xy[row] = point
    observed = ~np.isnan(xy[:, 0])
    for start, end in _runs(~observed):
        if 0 < start and end < len(times) and end - start <= MAX_GAP_FRAMES:
            for axis in (0, 1):
                xy[start:end, axis] = np.interp(times[start:end], [times[start - 1], times[end]],
                                                [xy[start - 1, axis], xy[end, axis]])
    for start, end in _runs(~np.isnan(xy[:, 0])):
        for axis in (0, 1):
            xy[start:end, axis] = _smooth(xy[start:end, axis])
    return xy, observed


def _range(values: np.ndarray) -> float | None:
    return None if np.isnan(values).all() else float(np.nanmax(values) - np.nanmin(values))


def measure_form(track: PoseTrack | None, release: int | None, throwing_hand: str | None) -> Form:
    if track is None or release is None or throwing_hand is None or len(track.samples) < 2:
        return Form(reason="リリースが決まらない")
    first, last = track.samples[0], track.samples[-1]
    seconds = last.timestamp - first.timestamp
    if seconds <= 0:
        return Form(reason="時刻が取れない")
    frames = round(WINDOW_SEC * (last.frame_index - first.frame_index) / seconds)
    samples = tuple(s for s in track.samples if release - frames <= s.frame_index <= release)
    if len(samples) < frames + 1:
        return Form(reason="リリース前の1秒が区間に入っていない")
    window = PoseTrack(track.role, samples)
    names = ("left_ear", "right_ear", "left_shoulder", "right_shoulder", "left_hip", "right_hip", f"{throwing_hand}_wrist")
    tracks = {name: _joint_track(window, name) for name in names}

    def middle(part: str) -> np.ndarray:
        return (tracks[f"left_{part}"][0] + tracks[f"right_{part}"][0]) / 2

    hip, head, wrist = middle("hip"), middle("ear"), tracks[f"{throwing_hand}_wrist"][0]
    torso = np.linalg.norm(middle("shoulder") - hip, axis=1)
    if np.isnan(torso).all():
        return Form(reason="胴長が取れない")
    scale = float(np.nanmedian(torso))

    def value(raw: float | None) -> float | None:
        return None if raw is None or np.isnan(raw) else round(raw / scale, 4)

    form = {
        "wrist_height": value(float(hip[-1, 1] - wrist[-1, 1])),
        "hip_drop": value(float(hip[-1, 1] - hip[0, 1])),
        "head_range_x": value(_range(head[:, 0])),
        "head_range_y": value(_range(head[:, 1])),
    }
    rate = min(float((tracks[f"left_{p}"][1] & tracks[f"right_{p}"][1]).mean()) for p in ("ear", "hip"))
    problems = []
    if any(v is None for v in form.values()):
        problems.append("取れない数値がある")
    if rate < MIN_OBSERVED_RATE:
        problems.append(f"耳か腰の観測率が低い（{rate:.0%}）")
    return Form(**form, needs_review=bool(problems), reason="・".join(problems) or None)
