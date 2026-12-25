"""配布しているキャップ検出モデルを取得し、中身を照合してから置く。

    fetch-cap-model                       # models/cap.onnx に置く
    fetch-cap-model --url <期限付きの URL>  # 置き場所だけを変える。照合は同じ

配布するモデルの版、URL、SHA-256 は cap_model.json に書く（training/release_cap.py が書き換える）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import ssl
import sys
import urllib.request
from pathlib import Path

from .console import tolerate_unprintable

MANIFEST = Path(__file__).with_name("cap_model.json")
TIMEOUT_SECONDS = 30


class ModelError(Exception):
    pass


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _tls() -> ssl.SSLContext:
    """ssl.create_default_context は、SSLKEYLOGFILE がある Windows で Python ごと落ちることがあるので使わない。証明書は確かめる。"""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return context


def download(url: str, expected: str, out: Path) -> None:
    """照合に通るまで out には触らない。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    try:
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS, context=_tls()) as response, part.open("wb") as f:
                while block := response.read(1 << 20):
                    f.write(block)
        except (OSError, ValueError) as exc:  # 期限付きの URL は秘密なので、文面に出さない
            raise ModelError(f"モデルを取得できません: {exc}") from exc
        if (found := sha256(part)) != expected:
            raise ModelError(f"取得したモデルの SHA-256 が違います（期待 {expected[:16]}、実際 {found[:16]}）")
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)


def fetch(out: Path, url: str | None = None, force: bool = False, manifest: Path = MANIFEST) -> str:
    release = json.loads(manifest.read_text(encoding="utf-8"))
    version = release["version"]
    if out.is_file():
        found = sha256(out)
        if found == release["sha256"]:
            return f"キャップ検出モデル {version} があります: {out}"
        if found not in release["previous"] and not force:
            return f"配布版ではないモデルがあるので、そのまま使います: {out}（配布版 {version} に替えるなら --force）"
    if not (source := url or release["url"]):
        return "キャップ検出モデルの配布先がまだ決まっていません。持っている PC から models/cap.onnx をコピーするか、docs/cap-detector.md の手順で作ってください"
    download(source, release["sha256"], out)
    return f"キャップ検出モデル {version} を置きました: {out}"


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="fetch-cap-model", description="配布しているキャップ検出モデルを取得する")
    p.add_argument("--out", type=Path, default=Path("models/cap.onnx"))
    p.add_argument("--url", help="取得元。既定は cap_model.json の URL")
    p.add_argument("--force", action="store_true", help="自分で学習したモデルなどがあっても、配布版に置き換える")
    args = p.parse_args(argv)
    try:
        print(fetch(args.out, args.url, args.force))
        return 0
    except ModelError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
