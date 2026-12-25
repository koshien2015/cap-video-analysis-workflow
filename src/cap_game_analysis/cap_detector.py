"""学習したモデル（YOLOX、ONNX）で、ホームベース付近のキャップの位置を1球ごとに求める。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping, Sequence

import cv2
import numpy as np

from .backends import BackendError, _session, _sha256
from .cap_dataset import REGION, Detection, crop
from .cap_path import fit_path
from .config import RuntimeConfig

DETECTOR_VERSION = "cap-yolox/0.1"
ZOOM = 2
FIRST, LAST = 4, 20
"""調べるコマ（リリースからのフレーム数、30fps の場合）"""
EDGE = 4
"""拡大するときに端の画素が変わらないよう、余分に切り出す幅"""
BATCH = 4
GRAY = np.array([0.114, 0.587, 0.299], dtype=np.float32)

Detector = Callable[[Sequence[np.ndarray]], list[Detection]]
"""入力の画像ごとに、最も確かな検出を (x, y, 信頼度) で返す。位置は範囲の左上からの px"""


def prepare(frames: Mapping[int, np.ndarray], offset: int, step: int, origin: tuple[int, int]) -> np.ndarray:
    """学習のとき（scripts/train_cap.py）と同じ入力を作る。"""
    side = REGION + 2 * EDGE
    views = []
    for k in (offset - step, offset, offset + step):
        gray = np.rint(crop(frames[k], origin[0] - EDGE, origin[1] - EDGE, side) @ GRAY).astype(np.float32)
        large = cv2.resize(gray, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC)
        views.append(np.clip(large[ZOOM * EDGE:-ZOOM * EDGE, ZOOM * EDGE:-ZOOM * EDGE], 0, 255))
    before, now, after = views
    return np.stack([now, 128 + (now - before) / 2, 128 + (now - after) / 2]).astype(np.float32)


def locate(frames: Mapping[int, np.ndarray], origin: tuple[int, int], fps: float, detector: Detector) -> dict[int, tuple[float, float]]:
    """frames の番号はリリースを 0 としたフレーム数。軌道が決まらなければ空を返す。"""
    pace = fps / 30
    step = max(1, round(pace))
    offsets = [k for k in range(round(FIRST * pace), round(LAST * pace) + 1, step) if all(j in frames for j in (k - step, k, k + step))]
    found = []
    for i in range(0, len(offsets), BATCH):
        some = offsets[i:i + BATCH]
        found += zip(some, detector([prepare(frames, k, step, origin) for k in some]))
    path = fit_path([(k, x, y, score) for k, (x, y, score) in found])
    return {int(k): (round(x + origin[0], 1), round(y + origin[1], 1)) for k, (x, y) in path.items()}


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
        return [(float(row[b, 0]) / ZOOM - 0.5, float(row[b, 1]) / ZOOM - 0.5, float(s[b])) for row, s, b in zip(out, score, best)]
