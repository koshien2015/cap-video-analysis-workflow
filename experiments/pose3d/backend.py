"""モデルごとのバックエンドに共通するところ。ファイルの取得と照合、実行先、左右反転。"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import torch

from cap_game_analysis.cap_model import download, sha256
from cap_game_analysis.pose3d.skeleton import H36M_NAMES

Files = dict[str, tuple[str, str]]
"""置き場所と、取得元の URL、SHA-256"""

_LEFT = [i for i, n in enumerate(H36M_NAMES) if n.startswith("left_")]
_RIGHT = [H36M_NAMES.index(H36M_NAMES[i].replace("left_", "right_")) for i in _LEFT]


class BackendError(RuntimeError):
    pass


def fetch(files: Files, folder: Path) -> None:
    for name, (url, expected) in files.items():
        if not (folder / name).is_file() or sha256(folder / name) != expected:
            download(url, expected, folder / name)


def verify(files: Files, folder: Path, backend: str) -> None:
    for name, (_, expected) in files.items():
        if not (folder / name).is_file():
            raise BackendError(f"モデルがありません: {name}（先に pose3d.py fetch --backend {backend} を実行してください）")
        if sha256(folder / name) != expected:
            raise BackendError(f"モデルの SHA-256 が違います: {name}（fetch で取得し直してください）")


def pick_device(name: str) -> torch.device:
    if name.startswith("cuda") and not torch.cuda.is_available():
        raise BackendError("GPU を使えません。CPU で動かすときは --device cpu を指定してください")
    return torch.device(name)


def flip(x: torch.Tensor) -> torch.Tensor:
    out = x.clone()
    out[..., _LEFT + _RIGHT, :] = x[..., _RIGHT + _LEFT, :]
    out[..., 0] *= -1
    return out


def load_class(folder: Path, module: str, name: str) -> type[torch.nn.Module]:
    """取得したモデルの定義を読む。照合が済んでから呼ぶ。"""
    sys.path.insert(0, str(folder))
    try:
        return getattr(importlib.import_module(module), name)
    finally:
        sys.path.remove(str(folder))


def restore(model: torch.nn.Module, weights: dict[str, torch.Tensor], device: torch.device) -> torch.nn.Module:
    model.load_state_dict({k.removeprefix("module."): v for k, v in weights.items()}, strict=True)
    return model.eval().to(device)
