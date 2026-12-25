"""PyTorch も YOLOX も要らない部分。"""

import hashlib
import json

import pytest

from cap_game_analysis.cap_model import ModelError
from cross_check import splits
from release_cap import release


def test_体育館ごとに抜く試合をまとめ素材の無い体育館は飛ばす():
    gyms = {"a": ["g1", "g2"], "b": ["g3", "素材なし"], "c": ["まだ"]}
    assert splits(gyms, ["g1", "g2", "g3"]) == {"a": ["g1", "g2"], "b": ["g3"]}


@pytest.mark.parametrize("gyms, message", [
    ({"a": ["g1"], "b": ["g2"]}, "gyms.json に足して"),
    ({"a": ["g1", "g3"], "b": ["g2", "g3"]}, "2つの体育館"),
    ({"a": ["g1", "g2", "g3"]}, "2つ以上")])
def test_同じ体育館を学習と採点に分ける恐れがあれば止める(gyms, message):
    with pytest.raises(ValueError, match=message):
        splits(gyms, ["g1", "g2", "g3"])


@pytest.fixture
def model(tmp_path):
    (tmp_path / "cap-2.0.0.onnx").write_bytes(b"two")
    (tmp_path / "manifest.json").write_text(json.dumps({"version": "1.0.0", "url": None, "sha256": "a" * 64, "previous": ["b" * 64]}))
    return tmp_path / "cap-2.0.0.onnx", tmp_path / "manifest.json"


def test_配布版を書き換え前の版の印を残す(model):
    path, manifest = model
    for _ in range(2):
        release(path, "2.0.0", path.as_uri(), manifest)
        assert json.loads(manifest.read_text()) == {
            "version": "2.0.0", "url": path.as_uri(), "sha256": hashlib.sha256(b"two").hexdigest(), "previous": ["b" * 64, "a" * 64]}


@pytest.mark.parametrize("version, change, message", [
    ("1.0.0", lambda u: u, "版を上げて"), ("3.0.0", lambda u: u, "ファイル名に版"),
    ("2.0.0", lambda u: u + "?sig=x", "期限付き"), ("2.0.0", lambda u: u.replace("cap-", "none-"), "取得できません")])
def test_配布できない指定なら書き換えない(model, version, change, message):
    path, manifest = model
    before = manifest.read_text()
    with pytest.raises(ModelError, match=message):
        release(path, version, change(path.as_uri()), manifest)
    assert manifest.read_text() == before
