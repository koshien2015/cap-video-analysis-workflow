"""投球候補の粗い検出。

投手のまわりの範囲で、連続する3フレームの差分がどちらも大きい画素の数を「動きの量」とする。
動きの量が普段（中央値）より大きく続く区間の始まりを、投球動作の始まりの候補にする。
OpenCV と NumPy だけで動き、推論は使わない。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

import cv2
import numpy as np

from .config import ActivityConfig, Rect


@dataclass(frozen=True)
class Candidate:
    start_frame: int
    end_frame: int
    """区間の終わり（この番号を含まない）"""
    onset_frame: int
    peak_activity: float
    threshold: float


def roi_slice(shape: tuple[int, int], roi: Rect | None) -> tuple[slice, slice]:
    height, width = shape
    if roi is None:
        return slice(0, height), slice(0, width)
    x, y, w, h = roi
    return slice(int(y * height), max(int(y * height) + 1, int((y + h) * height))), slice(
        int(x * width), max(int(x * width) + 1, int((x + w) * width))
    )


def activity_series(
    frames: Iterable[np.ndarray], roi: Rect | None, config: ActivityConfig
) -> tuple[np.ndarray, list[int]]:
    """グレースケールの画像列から、フレームごとの動きの量と、場面が切り替わったフレームの番号を返す。

    切り替わりの前後のフレームは動きの量を 0 にする（継ぎ目を投球と取り違えないため）。
    """
    kernel = np.ones((3, 3), np.uint8)
    values: list[float] = []
    cuts: list[int] = []
    prev2 = prev = prev_full = None
    for index, frame in enumerate(frames):
        if prev_full is not None and float(cv2.absdiff(frame, prev_full).mean()) > config.cut_mean_diff:
            cuts.append(index)
            prev2 = prev = None
        prev_full = frame
        ys, xs = roi_slice(frame.shape[:2], roi)
        cur = cv2.GaussianBlur(frame[ys, xs], (3, 3), 0)
        if prev2 is None or prev is None:
            values.append(0.0)
        else:
            d1 = cv2.absdiff(cur, prev) > config.diff_threshold
            d2 = cv2.absdiff(prev, prev2) > config.diff_threshold
            mask = cv2.morphologyEx((d1 & d2).astype(np.uint8), cv2.MORPH_OPEN, kernel)
            values.append(float(mask.sum()))
        prev2, prev = prev, cur
    return np.asarray(values, dtype=np.float64), cuts


def _moving_average(values: np.ndarray, window: int) -> np.ndarray:
    if window <= 1 or values.size == 0:
        return values
    return np.convolve(values, np.ones(window) / window, mode="same")


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """True が続く区間 [start, end) の一覧。"""
    padded = np.concatenate([[False], flags, [False]]).astype(np.int8)
    edges = np.flatnonzero(np.diff(padded))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]


def find_candidates(
    activity: np.ndarray, fps: float, config: ActivityConfig, cuts: Sequence[int] = ()
) -> list[Candidate]:
    """候補の区間は場面の切り替わりをまたがない。"""
    if activity.size == 0:
        return []
    smoothed = _moving_average(activity, max(1, round(config.smooth_sec * fps)))
    threshold = max(float(np.median(smoothed)) * config.threshold_factor, float(config.min_activity_px))
    runs = _runs(smoothed > threshold)
    merged: list[tuple[int, int]] = []
    gap = round(config.merge_gap_sec * fps)
    for start, end in runs:
        if merged and start - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    pre, post, longest = (round(s * fps) for s in (config.pre_sec, config.post_sec, config.max_window_sec))
    total = activity.size
    candidates = []
    for onset, run_end in merged:
        before = max((c for c in cuts if c <= onset), default=0)
        after = min((c for c in cuts if c > onset), default=total)
        start = max(before, onset - pre)
        end = min(after, total, run_end + post, start + longest)
        candidates.append(
            Candidate(start, end, onset, float(smoothed[onset:run_end].max()), threshold)
        )
    return _without_overlap(candidates)


def _without_overlap(candidates: list[Candidate]) -> list[Candidate]:
    """前後の余白で重なった区間は、後ろの区間の始まりで前の区間を切る。"""
    result: list[Candidate] = []
    for c in candidates:
        if result and result[-1].end_frame > c.start_frame:
            prev = result[-1]
            cut = max(prev.onset_frame + 1, c.start_frame)
            result[-1] = Candidate(prev.start_frame, cut, prev.onset_frame, prev.peak_activity, prev.threshold)
            c = Candidate(max(c.start_frame, cut), c.end_frame, c.onset_frame, c.peak_activity, c.threshold)
        result.append(c)
    return result
