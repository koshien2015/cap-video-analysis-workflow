from pathlib import Path

import numpy as np
import pytest

from cap_game_analysis.backends import BackendError, _providers, _session, build_backend
from cap_game_analysis.config import ModelConfig, RuntimeConfig

CACHE = Path.home() / ".cache" / "rtmlib" / "hub" / "checkpoints"
CACHED = all((CACHE / Path(url).name).with_suffix(".onnx").exists() or (CACHE / Path(url).name).exists()
             for url in (ModelConfig().detector, ModelConfig().pose))


def test_実行先はcudaならCUDAを先にしてCPUに戻れるようにする():
    assert _providers("cpu") == ["CPUExecutionProvider"]
    assert _providers("cuda:1") == [("CUDAExecutionProvider", {"device_id": 1}), "CPUExecutionProvider"]
    assert _providers("cuda")[0][1] == {"device_id": 0}


def test_GPUが無いのにcudaを指定したらわかるエラーにする(monkeypatch):
    import onnxruntime as ort

    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CPUExecutionProvider"])
    with pytest.raises(BackendError, match="onnxruntime-gpu"):
        _session("unused.onnx", RuntimeConfig(device="cuda"))


@pytest.mark.skipif(not CACHED, reason="重みが手元に無い（一度 analyze-game を実行すると取得される）")
def test_実際の重みで人のいない画像を推論すると空で記録にスレッド数とハッシュが残る():
    backend = build_backend(ModelConfig(), RuntimeConfig(inference_threads=1))
    assert backend.infer(np.full((360, 640, 3), 128, np.uint8)) == []
    info = backend.describe()
    assert info["inference_threads"] == 1 and info["providers"] == ["CPUExecutionProvider"]
    assert len(info["detector"]["sha256"]) == 16 and info["licence_checked"] is False


def test_CUDAの読み込みに失敗してCPUに落ちたらエラーにする(monkeypatch):
    import onnxruntime as ort

    class FellBack:
        def __init__(self, *args, **kwargs):
            pass

        def get_providers(self):
            return ["CPUExecutionProvider"]

    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"])
    monkeypatch.setattr(ort, "InferenceSession", FellBack)
    with pytest.raises(BackendError, match="CUDA を使えませんでした"):
        _session("unused.onnx", RuntimeConfig(device="cuda"))
