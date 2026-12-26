"""学習したモデル（YOLOX、ONNX）で、ホームベース付近のキャップの位置を1球ごとに求める。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping, Sequence

import cv2
import numpy as np

from .backends import BackendError, _session, _sha256
from .cap_dataset import INPUT, Detection, Region, crop
from .cap_path import fit_path
from .config import RuntimeConfig

DETECTOR_VERSION = "cap-yolox/0.2"
FIRST, LAST = 4, 20
"""調べるコマ（リリースからのフレーム数、30fps の場合）"""
BATCH = 4
GRAY = np.array([0.114, 0.587, 0.299], dtype=np.float32)

Detector = Callable[[Sequence[np.ndarray]], list[Detection]]
"""入力の画像ごとに、最も確かな検出を (x, y, 信頼度) で返す。位置は入力の画像の px"""


def prepare(frames: Mapping[int, np.ndarray], offset: int, step: int, region: Region) -> np.ndarray:
    """学習のとき（training/train_cap.py）と同じ入力を作る。"""
    views = []
    for k in (offset - step, offset, offset + step):
        gray = np.rint(crop(frames[k], *region) @ GRAY).astype(np.float32)
        views.append(np.clip(cv2.resize(gray, (INPUT, INPUT), interpolation=cv2.INTER_CUBIC), 0, 255))
    before, now, after = views
    return np.stack([now, 128 + (now - before) / 2, 128 + (now - after) / 2]).astype(np.float32)


def candidates(frames: Mapping[int, np.ndarray], region: Region, fps: float, detector: Detector,
               last: int = LAST) -> list[tuple[int, float, float, float]]:
    """コマごとに最も確かな候補を (コマ, x, y, 信頼度) で返す。位置は元の動画の px。"""
    pace = fps / 30
    step = max(1, round(pace))
    offsets = [k for k in range(round(FIRST * pace), round(last * pace) + 1, step) if all(j in frames for j in (k - step, k, k + step))]
    found = []
    for i in range(0, len(offsets), BATCH):
        some = offsets[i:i + BATCH]
        found += zip(some, detector([prepare(frames, k, step, region) for k in some]))
    left, top, side = region
    # 画素の中心は +0.5 の位置にある
    return [(k, left + x * side / INPUT - 0.5, top + y * side / INPUT - 0.5, score) for k, (x, y, score) in found]


def locate(frames: Mapping[int, np.ndarray], region: Region, fps: float, detector: Detector) -> dict[int, tuple[float, float]]:
    """frames の番号はリリースを 0 としたフレーム数。軌道が決まらなければ空を返す。"""
    return plate_path(candidates(frames, region, fps, detector), fps)


def plate_path(found: Sequence[tuple[int, float, float, float]], fps: float) -> dict[int, tuple[float, float]]:
    """捕球を探すために長く調べたときも、軌道は同じ範囲だけで決める。"""
    path = fit_path([f for f in found if f[0] <= round(LAST * fps / 30)])
    return {int(k): (round(x, 1), round(y, 1)) for k, (x, y) in path.items()}


class YoloxCapDetector:
    def __init__(self, path: Path, runtime: RuntimeConfig) -> None:
        if not Path(path).is_file():
            raise BackendError(f"キャップ検出モデルが見つかりません: {path}")
        self._session = _session(str(path), runtime)
        self._input = self._session.get_inputs()[0].name
        self.info = {"version": DETECTOR_VERSION, "sha256": _sha256(str(path))}

    def __call__(self, images: Sequence[np.ndarray]) -> list[Detection]:
        out = self._session.run(None, {self._input: np.stack(images)})[0]
        score = out[..., 4] * out[..., 5]
        best = score.argmax(axis=1)
        return [(float(row[b, 0]), float(row[b, 1]), float(s[b])) for row, s, b in zip(out, score, best)]
