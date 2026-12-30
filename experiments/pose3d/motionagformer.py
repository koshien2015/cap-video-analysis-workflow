"""MotionAGFormer-B（H36M、243コマ）で、2D骨格の並びから3Dを推定する。

MotionBERT と違い、画面全体の幅で正規化し、長さは243コマに決まっていて、骨盤の位置は出さない。
利用条件は docs/pose3d/model-survey.md。重みは研究・検証に限り、製品の機能には使わない。
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import torch

from backend import flip, load_class, pick_device, restore, verify

CODE = "4756fd1eb7cc73f0e991f091ff2280e030ab85f3"
_RAW = f"https://raw.githubusercontent.com/TaatiTeam/MotionAGFormer/{CODE}/model"
_WEIGHTS = "motionagformer-b-h36m.pth.tr"
MODEL = {"n_layers": 16, "dim_in": 3, "dim_feat": 128, "dim_rep": 512, "dim_out": 3, "mlp_ratio": 4, "num_heads": 8,
         "num_joints": 17, "neighbour_num": 2, "n_frames": 243}
"""公式の configs/h36m/MotionAGFormer-base.yaml と同じ値。書いていないものは既定値と同じ"""


class _Unused(torch.nn.Module):
    def __init__(self, *_: Any):
        raise NotImplementedError("DropPath は学習のときだけ使う")


@contextmanager
def _without_timm() -> Iterator[None]:
    """モデルの定義は timm の DropPath を読み込むが、推論では使わない。そのためだけに依存を増やさない。"""
    names = ("timm", "timm.models", "timm.models.layers")
    before = {n: sys.modules.get(n) for n in names}
    stubs = {n: ModuleType(n) for n in names}
    stubs[names[-1]].DropPath = _Unused  # type: ignore[attr-defined]
    sys.modules.update(stubs)
    try:
        yield
    finally:
        for name, module in before.items():
            if module is None:
                del sys.modules[name]
            else:
                sys.modules[name] = module


def _load_weights(path: Path) -> dict[str, torch.Tensor]:
    """学習の記録に numpy の数が混ざっているので、その型だけを許す。任意のコードが動く読み方はしない。"""
    scalar = np.float64(0).__reduce__()[0]
    allowed = [(scalar, "numpy.core.multiarray.scalar"), np.dtype, np.dtypes.Float64DType]
    with torch.serialization.safe_globals(allowed):
        return torch.load(path, map_location="cpu", weights_only=True)["model"]


def pad(x: np.ndarray, size: int) -> tuple[np.ndarray, slice]:
    """前後を端のコマで埋める。元のコマの場所も返す。"""
    before = (size - len(x)) // 2
    return np.pad(x, ((before, size - len(x) - before), (0, 0), (0, 0)), mode="edge"), slice(before, before + len(x))


class MotionAGFormerB:
    ID = "motionagformer-b"
    FILES = {
        "model/MotionAGFormer.py": (f"{_RAW}/MotionAGFormer.py", "d3e0bbce1bf72c5a0228a09438ef32cc470a2b56f02a11fd3548b084b4985ca7"),
        "model/modules/attention.py": (f"{_RAW}/modules/attention.py", "d87c9324c27bcd8b1d0f7283ba1abf059e72309ffa90937678e36e9901a0ba95"),
        "model/modules/graph.py": (f"{_RAW}/modules/graph.py", "77f72396ba6ca0a4a5861d5a65cb317b1683d617c60ca82518e9fdb9462e8982"),
        "model/modules/mlp.py": (f"{_RAW}/modules/mlp.py", "af3cdfa6b8c5905afd5b6eb430425a65b9d0898f44e1e8b3b74fd9cab0f69114"),
        "model/modules/tcn.py": (f"{_RAW}/modules/tcn.py", "dd5a1acd0470814bcac3c96989dcde07da54104ff46cf76c84bf0b7e215edcc6"),
        # 公式の SHA-256 は公開されていない。2026-12-30 に公式の README のリンクから取得したファイルの値
        _WEIGHTS: ("https://drive.usercontent.google.com/download?id=1Iii5EwsFFm9_9lKBUPfN8bV5LmfkNUMP&export=download&confirm=t",
                   "eb15d088aadf193524a0d6c4a40680a324292db2781f3f45abe3400d5a4b343b"),
    }
    max_frames = MODEL["n_frames"]

    def __init__(self, folder: Path, device: str):
        verify(self.FILES, folder, self.ID)
        self.device = pick_device(device)
        with _without_timm():
            model = load_class(folder, "model.MotionAGFormer", "MotionAGFormer")(**MODEL)
        self.model = restore(model, _load_weights(folder / _WEIGHTS), self.device)

    def describe(self) -> dict[str, Any]:
        return {"id": self.ID, "revision": CODE, "weights": {"name": _WEIGHTS, "sha256": self.FILES[_WEIGHTS][1]},
                "settings": {"flip_average": True, "normalize": "screen", "root": "input_2d", "pad": "edge"}}

    def infer(self, model_input: np.ndarray) -> np.ndarray:
        padded, keep = pad(np.asarray(model_input, dtype=np.float32), self.max_frames)
        with torch.inference_mode():
            x = torch.from_numpy(padded)[None].to(self.device)
            y = (self.model(x) + flip(self.model(flip(x)))) / 2
            y[:, :, 0] = 0  # 公式の評価と同じ。骨盤からの相対の値として学習されている
            return y[0].cpu().numpy()[keep]
