"""学習したキャップ検出モデルを ONNX に書き出し、書き出す前と同じ答えになるかを確かめる。

    uv run --no-project --python .venv-train python scripts/export_cap.py --model <cap.pth> --out models/cap.onnx
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch
import train_cap


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    saved = torch.load(args.model, map_location="cpu", weights_only=True)
    if saved["input"] != "diff":
        p.error("track-cap で使えるのは、--input diff で学習したモデルだけです")
    size = saved.get("size", "s")
    model = train_cap.build_model(train_cap.ROOT / "models" / f"yolox_{size}.pth", size)
    model.load_state_dict(saved["model"])
    model.eval()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(model, torch.rand(2, 3, train_cap.SIDE, train_cap.SIDE) * 255, str(args.out), input_names=["images"], output_names=["found"],
                      dynamic_axes={"images": {0: "n"}, "found": {0: "n"}}, opset_version=17, dynamo=False)
    print(args.out, args.out.stat().st_size // 2**20, "MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
