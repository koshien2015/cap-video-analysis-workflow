"""投球の骨格から、集計用の特徴量とリリース推定のずれによる変化を計算する。"""

from dataclasses import dataclass

import numpy as np

from .form import FORM_VERSION, METRICS, Form, measure_form
from .posetrack import PoseTrack
from .series import SERIES_VERSION, STEPS, STEP_HZ, measure_series, summarize


@dataclass(frozen=True)
class Metric:
    name: str
    value: float
    version: str
    at_sec: float | None = None
    release_error: float | None = None


@dataclass(frozen=True)
class Features:
    form: Form
    metrics: list[Metric]


def _scalars(form: Form, series: dict[str, np.ndarray]) -> dict[str, float | None]:
    values = {name: getattr(form, name) for name, _, _ in METRICS}
    return {**values, **summarize(series)}


def measure_features(track: PoseTrack, release: int | None, hand: str | None, fps: float) -> Features:
    """リリースを前後1フレームずらしたときの最大変化を、各指標の値に添える。"""
    form = measure_form(track, release, hand)
    if release is None:
        return Features(form, [])

    series = measure_series(track, release, hand, fps)
    neighbors = []
    for frame in (release - 1, release + 1):
        neighbors.append(_scalars(measure_form(track, frame, hand), measure_series(track, frame, hand, fps)))

    metrics = []
    form_keys = {name for name, _, _ in METRICS}
    for name, value in _scalars(form, series).items():
        if value is None:
            continue
        changes = [abs(other[name] - value) for other in neighbors if other[name] is not None]
        version = FORM_VERSION if name in form_keys else SERIES_VERSION
        metrics.append(Metric(name, value, version, release_error=max(changes, default=None)))

    for name, values in series.items():
        for step, value in zip(STEPS, values):
            if not np.isnan(value):
                metrics.append(Metric(name, float(value), SERIES_VERSION, at_sec=round(step / STEP_HZ, 4)))
    return Features(form, metrics)
