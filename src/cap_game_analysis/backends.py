"""人物検出と姿勢推定の差し替え口。

パイプラインは PoseBackend だけを知っている。今の実装は rtmlib（Apache-2.0）の前処理を借り、
推論セッションは ONNX Runtime を自前で作る（スレッド数と実行先を設定から渡すため）。
重みの学習データの利用条件は ModelConfig.licence_checked で記録する。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol, Sequence

import numpy as np

from .config import ModelConfig, RuntimeConfig

KEYPOINT_NAMES = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
)

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Person:
    box: Box
    """x1, y1, x2, y2（元の画素）"""
    box_score: float
    keypoints: np.ndarray
    """(17, 2) の画素座標"""
    scores: np.ndarray
    """(17,) の点の信頼度。モデルの値をそのまま持つ（1 を超えることがある）"""


class PoseBackend(Protocol):
    def describe(self) -> dict[str, Any]: ...

    def infer(self, frame: np.ndarray, select: Callable[[Box], bool] | None = None) -> list[Person]:
        """人を検出し、select が True を返した枠の人だけ姿勢を推定する（None なら全員）。"""
        ...


class BackendError(RuntimeError):
    pass


def _providers(device: str) -> list[Any]:
    if device.startswith("cuda"):
        index = int(device.split(":")[1]) if ":" in device else 0
        return [("CUDAExecutionProvider", {"device_id": index}), "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def _session(model_path: str, runtime: RuntimeConfig):
    import onnxruntime as ort

    if runtime.device.startswith("cuda") and hasattr(ort, "preload_dlls"):
        # 仮想環境に入れた CUDA と cuDNN の DLL を読む（PC 全体への CUDA の導入を不要にする）
        ort.preload_dlls(directory="")
    options = ort.SessionOptions()
    options.intra_op_num_threads = runtime.inference_threads
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    providers = _providers(runtime.device)
    available = set(ort.get_available_providers())
    if runtime.device.startswith("cuda") and "CUDAExecutionProvider" not in available:
        raise BackendError("device に cuda を指定しましたが、onnxruntime-gpu が入っていないか CUDA が使えません")
    session = ort.InferenceSession(model_path, sess_options=options, providers=providers)
    # CUDA の読み込みに失敗すると ONNX Runtime は黙って CPU で動くので、実際に使われたかを確かめる
    if runtime.device.startswith("cuda") and "CUDAExecutionProvider" not in session.get_providers():
        raise BackendError("CUDA を使えませんでした（CUDA か cuDNN の版が onnxruntime-gpu と合っていない可能性）")
    return session


def _resolve(model: str) -> str:
    if Path(model).is_file():
        return model
    from rtmlib.tools.file import download_checkpoint

    return download_checkpoint(model)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


class RtmlibBackend:
    """YOLOX で人を見つけ、枠ごとに RTMPose で17点を取る（トップダウン方式）。"""

    def __init__(self, models: ModelConfig, runtime: RuntimeConfig) -> None:
        import onnxruntime as ort
        import rtmlib
        from rtmlib import RTMPose, YOLOX

        self._models = models
        self._runtime = runtime
        det_path, pose_path = _resolve(models.detector), _resolve(models.pose)
        # rtmlib のクラスは前処理と後処理に使い、セッションは設定どおりに作り直す
        self._det = YOLOX(det_path, model_input_size=models.detector_input_size,
                          score_thr=models.detector_score_threshold, backend="onnxruntime", device="cpu")
        self._det.session = _session(det_path, runtime)
        self._pose = RTMPose(pose_path, model_input_size=models.pose_input_size, backend="onnxruntime", device="cpu")
        self._pose.session = _session(pose_path, runtime)
        self._info = {
            "detector": {"source": models.detector, "sha256": _sha256(det_path)},
            "pose": {"source": models.pose, "sha256": _sha256(pose_path)},
            "runtime": "onnxruntime",
            "runtime_version": ort.__version__,
            "device": runtime.device,
            "inference_threads": runtime.inference_threads,
            "rtmlib_version": getattr(rtmlib, "__version__", "unknown"),
            "licence_checked": models.licence_checked,
        }

    def describe(self) -> dict[str, Any]:
        """実行先は今のものを答える。GPU での推論に失敗すると、ONNX Runtime は途中で CPU に切り替えるため。"""
        return {**self._info, "providers": self._det.session.get_providers()}

    def _detect(self, frame: np.ndarray) -> list[tuple[Box, float]]:
        from rtmlib.tools.object_detection.post_processings import multiclass_nms

        image, ratio = self._det.preprocess(frame)
        outputs = self._det.inference(image)[0]
        threshold = self._models.detector_score_threshold
        if outputs.shape[-1] == 5:
            # NMS を中に含む書き出し: [x1, y1, x2, y2, score]（人だけを検出するモデル）
            dets = outputs[0]
            return [
                (tuple(float(v) / ratio for v in d[:4]), float(d[4])) for d in dets if float(d[4]) >= threshold
            ]
        size = self._det.model_input_size
        grids, strides = [], []
        for stride in (8, 16, 32):
            hs, ws = size[0] // stride, size[1] // stride
            xv, yv = np.meshgrid(np.arange(ws), np.arange(hs))
            grids.append(np.stack((xv, yv), 2).reshape(1, -1, 2))
            strides.append(np.full((1, hs * ws, 1), stride))
        grid, stride = np.concatenate(grids, 1), np.concatenate(strides, 1)
        out = outputs.copy()
        out[..., :2] = (out[..., :2] + grid) * stride
        out[..., 2:4] = np.exp(out[..., 2:4]) * stride
        pred = out[0]
        cx, cy, w, h = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
        boxes = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], 1) / ratio
        scores = pred[:, 4:5] * pred[:, 5:]
        dets, _ = multiclass_nms(boxes, scores, nms_thr=0.45, score_thr=self._models.detector_score_threshold)
        if dets is None:
            return []
        # 人（クラス 0）だけ
        return [(tuple(float(v) for v in d[:4]), float(d[4])) for d in dets if int(d[5]) == 0]

    def infer(self, frame: np.ndarray, select: Callable[[Box], bool] | None = None) -> list[Person]:
        detections = [d for d in self._detect(frame) if select is None or select(d[0])]
        if not detections:
            return []
        keypoints, scores = self._pose(frame, bboxes=[list(box) for box, _ in detections])
        return [
            Person(box, score, np.asarray(kp, dtype=np.float64), np.asarray(sc, dtype=np.float64))
            for (box, score), kp, sc in zip(detections, keypoints, scores)
        ]


def build_backend(models: ModelConfig, runtime: RuntimeConfig) -> PoseBackend:
    return RtmlibBackend(models, runtime)


def boxes_of(people: Sequence[Person]) -> list[Box]:
    return [p.box for p in people]
