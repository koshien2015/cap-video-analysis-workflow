"""1球ぶんの3D推定を実行し、もとの骨格とは別の場所に保存する。

人が入力した表（inputs.sqlite）は開かない。読むだけでも、取り込みで書き換わることがあるため。
リリースは結果に含めない。直しても推論をやり直さずに済むよう、使う側がそのつど読む。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from ..posetrack import from_pose_json
from ..video import VideoError, probe
from ..workspace import Workspace, read_json, write_json
from .lifting import INTERPOLATED, MAX_GAP_SEC, MIN_SCORE, MISSING, PREPARE_VERSION, LiftError, LiftInput, prepare
from .skeleton import H36M_NAMES, RECIPE
from .windows import infer_long

SCHEMA_VERSION = "pose3d/0.1"


class Lifter(Protocol):
    max_frames: int

    def describe(self) -> dict[str, Any]:
        """id、revision、weights と、結果を変える設定のすべて。

        settings の normalize が screen なら画面の幅で正規化した入力を渡す。root が input_2d なら骨盤の位置を2Dから補う。
        """
        ...

    def infer(self, model_input: np.ndarray) -> np.ndarray:
        """(T, 17, 3) の入力から、同じ並びの x（右）、y（下）、z（奥）を返す。"""
        ...


@dataclass(frozen=True)
class Result:
    path: Path
    cached: bool
    document: dict


def _inference(stretch: int) -> dict:
    return {"stretch": stretch, "fill": "linear", "window_overlap": 0.5}


def _run_id(backend: dict, stretch: int, source_sha256: str) -> str:
    inference = _inference(stretch)
    key = json.dumps([SCHEMA_VERSION, PREPARE_VERSION, backend, inference, source_sha256], sort_keys=True)
    return hashlib.sha256(key.encode()).hexdigest()[:12]


_ROOTS = {
    None: "pelvis。root はモデルの出力のままの骨盤の位置で、モデルは最初のコマの骨盤の奥行きが0に近くなるよう学習されている",
    "input_2d": "pelvis。モデルは骨盤の位置を出さないので、root の x と y は2Dの骨格の値、z は0。奥への移動は分からない",
}


def _setting(backend: dict, name: str) -> str | None:
    return backend.get("settings", {}).get(name)


def _screen(ws: Workspace, pitch_id: str) -> tuple[int, int]:
    try:
        info = probe(ws.pitch_dir(pitch_id) / "clip.mp4")
    except VideoError as exc:
        raise LiftError(f"{pitch_id} の動画から画面の大きさを読めません: {exc}") from exc
    return info.width, info.height


def _point(values: np.ndarray) -> list[float]:
    return [round(float(v), 6) for v in values]


def _frame(lift: LiftInput, output: np.ndarray, i: int) -> dict:
    state, root = lift.state[i], output[i, 0]
    rootless = state[0] == MISSING
    joints = [None if rootless or s == MISSING else _point(p - root) for s, p in zip(state, output[i])]
    flags = ["estimated_3d"]
    if INTERPOLATED in state:
        flags.append("interpolated_input")
    if None in joints:
        flags.append("missing_joints")
    return {
        "source_frame": int(lift.frames[i]),
        "time_sec": float(lift.times[i]),
        "root": None if rootless else _point(root),
        "joints": joints,
        "input_state": list(state),
        "observed_2d_confidence": [None if np.isnan(c) else round(float(c), 4) for c in lift.observed_confidence[i]],
        "model_uncertainty": [None] * len(H36M_NAMES),
        "quality_flags": flags,
    }


def _document(ws: Workspace, pitch_id: str, fps: float, lift: LiftInput, output: np.ndarray, backend: dict, stretch: int, source: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "video_id": ws.root.name,
        "pitch_id": pitch_id,
        "role": "pitcher",
        "backend": backend,
        "source": {"file": "pitcher.pose.json", "sha256": source},
        "preprocess": {
            "version": PREPARE_VERSION, "min_score": MIN_SCORE, "max_gap_sec": MAX_GAP_SEC,
            "crop_px": dict(zip(("x", "y", "side"), lift.crop)),
            "joint_sources": {k: list(v) for k, v in RECIPE.items()},
        },
        "inference": _inference(stretch),
        "postprocess": "none",
        "fps_source": fps,
        "fps_inference": fps * stretch,
        "coordinate_system": {
            "space": "root_relative",
            "root": _ROOTS[_setting(backend, "root")],
            "axes": "x は画像の右、y は画像の下、z はカメラから奥",
            "unit": "normalized",
            "scale": "x と y の1は crop_px.side の半分。z の縮尺はモデルの推定で、実際の長さではない",
        },
        "temporal_mode": "offline_bidirectional",
        "joint_names": list(H36M_NAMES),
        "frames": [_frame(lift, output, i) for i in range(len(lift.frames))],
    }


def infer_pitch(ws: Workspace, pitch_id: str, lifter: Lifter, stretch: int = 1) -> Result:
    """stretch は、コマの間を直線で埋めて時間を引き伸ばす倍率。結果には元のコマだけを残す。"""
    pose_file = ws.pitch_dir(pitch_id) / "pitcher.pose.json"
    if not re.fullmatch(r"pitch-\d+", pitch_id) or not pose_file.is_file():
        raise LiftError(f"投手の骨格がありません: {ws.root.name} の {pitch_id}")
    raw = pose_file.read_bytes()
    source, backend = hashlib.sha256(raw).hexdigest(), lifter.describe()
    path = ws.pitch_dir(pitch_id) / "pose3d" / backend["id"] / _run_id(backend, stretch, source) / "pose3d.json"
    if (saved := read_json(path)) is not None:
        return Result(path, True, saved)

    pose = json.loads(raw)
    fps = float(pose["meta"]["fps"])
    screen = _screen(ws, pitch_id) if _setting(backend, "normalize") == "screen" else None
    lift = prepare(from_pose_json(pose), fps, screen)
    output = infer_long(lifter, lift.model_input, stretch)
    if output.shape != lift.model_input.shape or not np.isfinite(output).all():
        raise LiftError(f"{pitch_id} の推定結果の形が違うか、数でない値があります")
    if _setting(backend, "root") == "input_2d":
        output[..., :2] += lift.model_input[:, :1, :2]
    document = _document(ws, pitch_id, fps, lift, output, backend, stretch, source)
    write_json(path, document)
    return Result(path, False, document)
