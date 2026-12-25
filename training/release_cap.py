"""アップロードしたモデルを、配布版として cap_model.json に書く。

    uv run --no-sync python training/release_cap.py --model models/cap.onnx --version 0.3.0 --url https://.../cap-0.3.0.onnx

URL から実際に取得して、手元のモデルと同じ中身のときだけ書く。アップロードはしない。
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cap_game_analysis.cap_model import MANIFEST, ModelError, download, sha256  # noqa: E402


def release(model: Path, version: str, url: str, manifest: Path = MANIFEST) -> None:
    before, digest = json.loads(manifest.read_text(encoding="utf-8")), sha256(model)
    if version == before["version"] and digest != before["sha256"]:
        raise ModelError(f"{version} は別の中身で使っています。版を上げてください")
    if version not in url.split("?")[0].rsplit("/", 1)[-1]:
        raise ModelError(f"上書きを防ぐため、ファイル名に版（{version}）を入れてください")
    if "?" in url:
        raise ModelError("期限付きの URL は書けません。リポジトリに残るので、? の付かない URL を渡してください")
    with tempfile.TemporaryDirectory() as folder:
        download(url, digest, Path(folder) / "cap.onnx")
    # 前の配布版を使っている PC で、新しい版に置き換えてよいと分かるように残す
    previous = [s for s in dict.fromkeys([*before["previous"], before["sha256"]]) if s != digest]
    after = {"version": version, "url": url, "sha256": digest, "previous": previous}
    manifest.write_text(json.dumps(after, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--url", required=True)
    args = p.parse_args()
    try:
        release(args.model, args.version, args.url)
    except ModelError as exc:
        p.error(str(exc))
    print(f"{MANIFEST} を書き換えました。コミットすると、次の準備から {args.version} が使われます")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
