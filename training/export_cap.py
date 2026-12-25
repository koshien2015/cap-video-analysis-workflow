"""学習したキャップ検出モデルを ONNX に書き出し、書き出す前と同じ答えになるかを確かめる。

    uv run --project training python training/export_cap.py --model <cap.pth> --out models/cap.onnx
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import onnxruntime
import torch
import train_cap

BOX_PX, SCORE = 0.1, 0.01
"""書き出す前との差の上限。枠は入力の px"""


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    model, saved = train_cap.load_trained(args.model)
    if saved["input"] != "diff":
        p.error("track-cap で使えるのは、--input diff で学習したモデルだけです")
    model.eval()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # 確かめ終わるまで、今のモデルを上書きしない
    part = args.out.with_name(args.out.name + ".part")
    torch.onnx.export(model, torch.rand(2, 3, train_cap.SIDE, train_cap.SIDE) * 255, str(part), input_names=["images"], output_names=["found"],
                      dynamic_axes={"images": {0: "n"}, "found": {0: "n"}}, opset_version=17, dynamo=False)
    images = torch.rand(3, 3, train_cap.SIDE, train_cap.SIDE) * 255
    with torch.no_grad():
        expected = model(images).numpy()
    found = onnxruntime.InferenceSession(part.read_bytes(), providers=["CPUExecutionProvider"]).run(None, {"images": images.numpy()})[0]
    gap = np.abs(found - expected)
    if gap[..., :4].max() > BOX_PX or gap[..., 4:].max() > SCORE:
        part.unlink()
        p.error(f"書き出す前と答えが違います（枠 {gap[..., :4].max():.3f}px、信頼度 {gap[..., 4:].max():.4f}）")
    part.replace(args.out)
    print(f"書き出す前との差は、枠 {gap[..., :4].max():.4f}px、信頼度 {gap[..., 4:].max():.5f} 以内")
    print(args.out, args.out.stat().st_size // 2**20, "MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
