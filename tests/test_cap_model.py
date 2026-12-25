import hashlib
import json
import ssl

import pytest

from cap_game_analysis import cap_model
from cap_game_analysis.cap_model import MANIFEST, ModelError, fetch, main

NEW, OLD = b"new model", b"old model"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def place(tmp_path):
    source, manifest = tmp_path / "served.onnx", tmp_path / "cap_model.json"
    source.write_bytes(NEW)
    manifest.write_text(json.dumps({"version": "9.0.0", "url": source.as_uri(), "sha256": _sha(NEW), "previous": [_sha(OLD)]}), encoding="utf-8")
    return source, manifest, tmp_path / "models" / "cap.onnx"


def test_無ければ取得して照合してから置く(place):
    _, manifest, out = place
    assert "9.0.0 を置きました" in fetch(out, manifest=manifest)
    assert [f.name for f in out.parent.iterdir()] == ["cap.onnx"]
    assert out.read_bytes() == NEW


def test_同じ版があれば取得しない(place):
    source, manifest, out = place
    fetch(out, manifest=manifest)
    source.unlink()
    assert "あります" in fetch(out, manifest=manifest)


def test_前の配布版は新しい版に替え自分で学習したモデルは残す(place):
    _, manifest, out = place
    out.parent.mkdir()
    out.write_bytes(OLD)
    fetch(out, manifest=manifest)
    assert out.read_bytes() == NEW
    out.write_bytes(b"mine")
    assert "そのまま使います" in fetch(out, manifest=manifest)
    assert out.read_bytes() == b"mine"
    fetch(out, force=True, manifest=manifest)
    assert out.read_bytes() == NEW


@pytest.mark.parametrize("broken", [True, False])
def test_中身が違うか取得できなければ今のモデルを残す(place, broken):
    source, manifest, out = place
    out.parent.mkdir()
    out.write_bytes(OLD)
    if broken:
        source.write_bytes(b"broken")
    else:
        source.unlink()
    with pytest.raises(ModelError, match="SHA-256 が違います" if broken else "取得できません"):
        fetch(out, manifest=manifest)
    assert [(f.name, f.read_bytes()) for f in out.parent.iterdir()] == [("cap.onnx", OLD)]


def test_配布先が決まっていなければ置き方を知らせURLを渡せば取得する(place, monkeypatch, capsys):
    source, manifest, out = place
    manifest.write_text(json.dumps(json.loads(manifest.read_text(encoding="utf-8")) | {"url": None}), encoding="utf-8")
    monkeypatch.setattr(cap_model, "fetch", lambda *a: fetch(*a, manifest=manifest))
    assert main(["--out", str(out)]) == 0
    assert "まだ決まっていません" in capsys.readouterr().out and not out.exists()
    assert main(["--out", str(out), "--url", source.as_uri()]) == 0
    assert out.read_bytes() == NEW
    out.unlink()
    assert main(["--out", str(out), "--url", "ただの文字"]) == 2
    assert "取得できません" in capsys.readouterr().err


def test_同梱の配布情報は形がそろっている():
    release = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert set(release) == {"version", "url", "sha256", "previous"}
    assert all(len(s) == 64 for s in [release["sha256"], *release["previous"]])
    assert release["url"] is None or release["url"].startswith("https://")


def test_通信の記録先が設定されていても証明書を確かめて通信できる(monkeypatch, tmp_path):
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "keys.log"))
    context = cap_model._tls()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert context.keylog_filename is None
