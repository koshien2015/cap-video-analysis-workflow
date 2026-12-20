"""リリース前の2秒の姿勢を、決まった時刻の並びにそろえて出す。球種の差が出始める時点を調べるために使う。

座標は腰の中点を原点、胴の長さを 1 とする。平滑化は、その時刻までの3点の中央値だけにする。
後の時刻を混ぜると、差の出始めが実際より早く見えるため。
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from .backends import Person
from .posetrack import PoseTrack, joint, torso_length

SERIES_VERSION = "series/0.2"
STEP_HZ = 30
STEPS = tuple(range(-2 * STEP_HZ, 1))
"""リリースを 0 とした番号。1つが 1/30 秒。1秒だけだと、差の出始めが範囲の端に隠れる"""
MIN_SCORE = 0.3
SERIES = (
    ("glove_height", "投げない手の高さ", "腰からの高さ"),
    ("throw_height", "投げる手の高さ", "腰からの高さ"),
    ("lean", "体の傾き", "腰に対する肩の左右のずれ。プラスは画面の右"),
)


def _middle(person: Person | None, part: str) -> np.ndarray | None:
    left, right = (joint(person, f"{side}_{part}", MIN_SCORE) for side in ("left", "right"))
    return None if left is None or right is None else (left + right) / 2


def _trailing_median(values: np.ndarray) -> np.ndarray:
    out = np.full(len(values), np.nan)
    for i in range(len(values)):
        window = values[max(0, i - 2):i + 1]
        window = window[~np.isnan(window)]
        if len(window):
            out[i] = np.median(window)
    return out


def measure_series(track: PoseTrack, release: int | None, throwing_hand: str | None, fps: float) -> dict[str, np.ndarray]:
    """系列の名前 → STEPS の各時刻の値。取れない時刻は NaN。"""
    if release is None or throwing_hand is None:
        return {}
    scale = torso_length([s for s in track.samples if s.frame_index <= release], 0.5)
    if not scale:
        return {}
    glove = "left" if throwing_hand == "right" else "right"
    people = {s.frame_index: s.person for s in track.samples}

    def height(name: str) -> Callable[[Person | None, np.ndarray], float]:
        def measure(person: Person | None, hip: np.ndarray) -> float:
            point = joint(person, name, MIN_SCORE)
            return np.nan if point is None else (hip[1] - point[1]) / scale
        return measure

    def lean(person: Person | None, hip: np.ndarray) -> float:
        shoulder = _middle(person, "shoulder")
        return np.nan if shoulder is None else (shoulder[0] - hip[0]) / scale

    measures = {"glove_height": height(f"{glove}_wrist"), "throw_height": height(f"{throwing_hand}_wrist"), "lean": lean}
    raw = {name: np.full(len(STEPS), np.nan) for name in measures}
    for i, step in enumerate(STEPS):
        person = people.get(release + round(step * fps / STEP_HZ))
        hip = _middle(person, "hip")
        if hip is not None:
            for name, measure in measures.items():
                raw[name][i] = measure(person, hip)
    return {name: _trailing_median(values) for name, values in raw.items()}


def summarize(series: dict[str, np.ndarray]) -> dict[str, float | None]:
    """1球を1つの数で表す値。最高の高さは、リリース前の1秒から取る。"""
    glove, lean = series.get("glove_height"), series.get("lean")
    glove = None if glove is None else glove[-STEP_HZ - 1:]
    return {
        "glove_peak": None if glove is None or np.isnan(glove).all() else float(np.nanmax(glove)),
        "lean_release": None if lean is None or np.isnan(lean[-1]) else float(lean[-1]),
    }
