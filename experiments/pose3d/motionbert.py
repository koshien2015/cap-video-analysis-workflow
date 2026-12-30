"""MotionBERT-Lite（H36M で微調整した global 版）で、2D骨格の並びから3Dを推定する。

モデルの定義と重みはリポジトリに入れず、決まった版を取得して SHA-256 を確かめてから読む。
利用条件は docs/pose3d/model-survey.md。重みは研究・検証に限り、製品の機能には使わない。
"""

from __future__ import annotations

import importlib
import sys
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import torch

from cap_game_analysis.cap_model import download, sha256
from cap_game_analysis.pose3d.skeleton import H36M_NAMES

CODE = "705d3a95354db8bdb696b3492e47a3b5537174ff"
WEIGHTS = "370a9196aa3c89198b134c82476143b01c0fb32c"
_RAW = f"https://raw.githubusercontent.com/Walter0807/MotionBERT/{CODE}"
_HUB = f"https://huggingface.co/walterzhu/MotionBERT/resolve/{WEIGHTS}/checkpoint/pose3d/FT_MB_lite_MB_ft_h36m_global_lite"

FILES = {
    "lib/model/DSTformer.py": (f"{_RAW}/lib/model/DSTformer.py", "0896b29872b10f55be8902ceceacb9febe7876fa2065d5f9dd670fbb902f2f47"),
    "lib/model/drop.py": (f"{_RAW}/lib/model/drop.py", "44b1af7912ae46c62c5b74712dae31697afc697e788c8dd9c5050602a2397173"),
    "best_epoch.bin": (f"{_HUB}/best_epoch.bin", "9811155371db4ca5d20f31a36a232d41012e12e1333882888a564d741861148f"),
}
MODEL = {"dim_in": 3, "dim_out": 3, "dim_feat": 256, "dim_rep": 512, "depth": 5, "num_heads": 8, "mlp_ratio": 4,
         "num_joints": 17, "maxlen": 243, "att_fuse": True, "norm_layer": partial(torch.nn.LayerNorm, eps=1e-6)}
"""公式の configs/pose3d/MB_ft_h36m_global_lite.yaml と load_backbone と同じ値"""

_LEFT = [i for i, n in enumerate(H36M_NAMES) if n.startswith("left_")]
_RIGHT = [H36M_NAMES.index(H36M_NAMES[i].replace("left_", "right_")) for i in _LEFT]


class BackendError(RuntimeError):
    pass


def default_folder() -> Path:
    return Path(__file__).resolve().parents[2] / "models" / "pose3d" / "motionbert-lite"


def fetch(folder: Path) -> None:
    for name, (url, expected) in FILES.items():
        if not (folder / name).is_file() or sha256(folder / name) != expected:
            download(url, expected, folder / name)


def pick_device(name: str) -> torch.device:
    if name.startswith("cuda") and not torch.cuda.is_available():
        raise BackendError("GPU を使えません。CPU で動かすときは --device cpu を指定してください")
    return torch.device(name)


def flip(x: torch.Tensor) -> torch.Tensor:
    out = x.clone()
    out[..., _LEFT + _RIGHT, :] = x[..., _RIGHT + _LEFT, :]
    out[..., 0] *= -1
    return out


def _model_class(folder: Path) -> type[torch.nn.Module]:
    sys.path.insert(0, str(folder))
    try:
        return importlib.import_module("lib.model.DSTformer").DSTformer
    finally:
        sys.path.remove(str(folder))


class MotionBertLite:
    max_frames = MODEL["maxlen"]

    def __init__(self, folder: Path, device: str):
        for name, (_, expected) in FILES.items():
            if not (folder / name).is_file():
                raise BackendError(f"モデルがありません: {name}（先に pose3d.py fetch --backend motionbert-lite を実行してください）")
            if sha256(folder / name) != expected:
                raise BackendError(f"モデルの SHA-256 が違います: {name}（fetch で取得し直してください）")
        self.device = pick_device(device)
        saved = torch.load(folder / "best_epoch.bin", map_location="cpu", weights_only=True)["model_pos"]
        self.model = _model_class(folder)(**MODEL)
        self.model.load_state_dict({k.removeprefix("module."): v for k, v in saved.items()}, strict=True)
        self.model.eval().to(self.device)

    def describe(self) -> dict[str, Any]:
        return {"id": "motionbert-lite", "revision": CODE,
                "weights": {"name": "FT_MB_lite_MB_ft_h36m_global_lite", "revision": WEIGHTS, "sha256": FILES["best_epoch.bin"][1]},
                "settings": {"flip_average": True}}

    def infer(self, model_input: np.ndarray) -> np.ndarray:
        with torch.inference_mode():
            x = torch.from_numpy(np.asarray(model_input, dtype=np.float32))[None].to(self.device)
            y = (self.model(x) + flip(self.model(flip(x)))) / 2
            # 公式の infer_wild.py は、最初のコマの骨盤の奥行きだけを0に書き換える。そのコマの骨格がゆがむので、ここではしない
            return y[0].cpu().numpy()
