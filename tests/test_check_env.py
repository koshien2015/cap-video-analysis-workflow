import sys
import types

import pytest

from cap_game_analysis import backends, check_env
from cap_game_analysis.config import RuntimeConfig


class Fake:
    def infer(self, frame, select=None):
        return []

    def describe(self):
        return {"providers": ["CPUExecutionProvider"], "runtime_version": "x"}


def test_使えるときは0で失敗があれば残りも確かめて1(monkeypatch, capsys):
    monkeypatch.setattr(check_env, "build_backend", lambda m, r: Fake())
    assert check_env.main([]) == 0
    monkeypatch.setattr(check_env.shutil, "which", lambda name: None)
    assert check_env.main(["--device", "cuda:0"]) == 1
    out = capsys.readouterr().out
    assert "[NG] GPU" in out and "[OK] 推論" in out.split("[NG] GPU")[1]


@pytest.mark.parametrize("device,expected", [("cuda:0", [""]), ("cpu", [])])
def test_CUDAのときだけ仮想環境のDLLを先に読む(monkeypatch, device, expected):
    calls = []

    class Session:
        def __init__(self, *args, providers, **kwargs):
            assert calls == expected
            self.names = [p if isinstance(p, str) else p[0] for p in providers]

        def get_providers(self):
            return self.names

    fake = types.SimpleNamespace(
        SessionOptions=types.SimpleNamespace, ExecutionMode=types.SimpleNamespace(ORT_SEQUENTIAL=0),
        InferenceSession=Session, preload_dlls=lambda directory: calls.append(directory),
        get_available_providers=lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"])
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    backends._session("m.onnx", RuntimeConfig(device=device))
    assert calls == expected
