"""キャップ検出モデル（YOLOX-s、1クラス）を学習し、学習に使わなかった会場で採点する。

    uv run --project training python training/train_cap.py --stretch --hold c1516 --out <出力先>

解析の環境（ルートの .venv）には PyTorch を入れない。準備は docs/cap-detector.md を参照。
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "models" / "yolox-src")]

from yolox.models import YOLOPAFPN, YOLOX, YOLOXHead  # noqa: E402

from cap_game_analysis.cap_dataset import CUT, INPUT, score_detections  # noqa: E402

ZOOM = 2
"""拡大率の基準。試合ごとの拡大率は、これに scales を掛けたもの"""
SIDE = INPUT
FULL = CUT
TENSORS = ("images", "caps", "centers", "sizes", "scales", "shifts")
TRAIN_SIDE = 576
"""学習では、範囲の一部だけを見せて計算を減らす。拡大率は採点のときと同じ"""
MIN_BOX, MAX_BOX = 8.0, 40.0
"""枠の大きさの下限と上限（2倍に拡大する試合での元の動画の px）。上限を超えるものは、腕などと塊がつながった測り損ね"""
RADIUS = 6.0
SCALES = {"s": (0.33, 0.50), "m": (0.67, 0.75)}
"""YOLOX の深さと幅の倍率"""
THRESHOLDS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


def load(path: Path, kind: str) -> dict:
    data = np.load(path)
    images = torch.from_numpy(data["images"])
    if kind != "rgb":
        weight = torch.tensor([0.114, 0.587, 0.299])
        chosen = torch.stack([(im.float() @ weight).round().byte() for im in images])
    else:
        chosen = images[:, 1].permute(0, 3, 1, 2).contiguous()
    caps, sizes = data["has_cap"], data["sizes"].copy()
    left, top, side = data["region"]
    scale = SIDE / side / ZOOM
    shift = np.array([left, top]) + side / 2 - data["origin"] - FULL / 2
    good = caps & (sizes.min(1) > 0) & (sizes.max(1) <= MAX_BOX / scale)
    sizes[~good] = np.median(sizes[good], axis=0)
    centers = np.where(caps[:, None], data["centers"], 0).astype(np.float32)
    return {"game": path.stem, "images": chosen, "caps": torch.from_numpy(caps), "centers": torch.from_numpy(centers),
            "sizes": torch.from_numpy(np.maximum(sizes, MIN_BOX / scale).astype(np.float32)),
            "scales": torch.full((len(caps),), float(scale)), "shifts": torch.tensor(shift, dtype=torch.float32).repeat(len(caps), 1),
            "frames": data["frames"], "pitches": data["pitches"]}


def warp(images, centers, sizes, scale, shift, flip, side=SIDE):
    """範囲の中心のまわりで拡大、移動、反転し、入力の大きさにする。位置と大きさも同じだけ動かす。"""
    n = len(images)
    sign = torch.where(flip, -1.0, 1.0)
    half = side / ZOOM / 2 / scale  # 横と縦で別の拡大率
    theta = torch.zeros(n, 2, 3, device=images.device)
    theta[:, 0, 0], theta[:, 1, 1] = sign * half[:, 0] / (FULL / 2), half[:, 1] / (FULL / 2)
    theta[:, :, 2] = shift / (FULL / 2)
    grid = F.affine_grid(theta, (n, 3, side, side), align_corners=False)
    out = F.grid_sample(images.float(), grid, mode="bicubic", padding_mode="zeros", align_corners=False).clamp(0, 255)
    # 画素の中心は +0.5 の位置にある
    relative = (centers + 0.5 - FULL / 2 - shift) * scale * ZOOM
    relative = torch.stack([relative[:, 0] * sign, relative[:, 1]], 1)
    return out, relative + side / 2, sizes * scale * ZOOM


def differences(images):
    """前・今・次のコマを、今のコマと、前後それぞれとの差に直す。止まった物は差が 0（灰色）になる。"""
    before, now, after = images.unbind(1)
    return torch.stack([now, 128 + (now - before) / 2, 128 + (now - after) / 2], 1)


def batch_of(data, index, train):
    device = data["images"].device
    n = len(index)
    side = TRAIN_SIDE if train else SIDE
    base = data["scales"][index][:, None]
    if train:
        scale = torch.exp((torch.rand(n, 1, device=device) - 0.5) * 0.6).expand(n, 2) * base
        if data.get("stretch"):
            # ぶれて細長く写ったキャップに慣れさせる
            ratio = torch.exp((torch.rand(n, 1, device=device) - 0.5) * 0.8)
            scale = scale * torch.cat([ratio, 1 / ratio], 1)
        # 画像の外まで見せない
        scale = scale.clamp(min=TRAIN_SIDE / ZOOM / FULL)
        half = TRAIN_SIDE / ZOOM / 2 / scale
        limit = FULL / 2 - half
        place = torch.rand(n, 2, device=device) * 2 - 1
        # キャップがあるコマは窓のどこかに必ず入れ、無いコマは範囲全体から選ぶ
        near = data["centers"][index] - FULL / 2 + place * half * 0.95
        shift = torch.where(data["caps"][index][:, None], near, place * limit).clamp(-limit, limit)
        flip = torch.rand(n, device=device) < 0.5
    else:
        scale, shift, flip = base.expand(n, 2), data["shifts"][index], torch.zeros(n, device=device, dtype=torch.bool)
    images, centers, sizes = warp(data["images"][index], data["centers"][index], data["sizes"][index], scale, shift, flip, side)
    if train:
        gain = 1 + (torch.rand(n, 1, 1, 1, device=device) - 0.5) * 0.6
        tint = 1 + (torch.rand(n, 3, 1, 1, device=device) - 0.5) * (0.2 if data["kind"] == "rgb" else 0)
        bias = (torch.rand(n, 1, 1, 1, device=device) - 0.5) * 40
        images = (images * gain * tint + bias + torch.randn_like(images) * 4 * torch.rand(n, 1, 1, 1, device=device)).clamp(0, 255)
    if data["kind"] == "diff":
        images = differences(images)
    inside = data["caps"][index] & ((centers > 4) & (centers < side - 4)).all(1)
    labels = torch.zeros(n, 1, 5, device=device)
    labels[inside, 0, 1:] = torch.cat([centers, sizes], 1)[inside]
    return images, labels


def build_model(weights: Path | None = None, size: str = "s"):
    depth, width = SCALES[size]
    model = YOLOX(YOLOPAFPN(depth, width), YOLOXHead(1, width))
    for m in model.modules():
        if isinstance(m, torch.nn.BatchNorm2d):
            m.eps, m.momentum = 1e-3, 0.03
    model.head.initialize_biases(1e-2)
    if weights:
        own = model.state_dict()
        saved = torch.load(weights, map_location="cpu", weights_only=True)["model"]
        model.load_state_dict({k: v for k, v in saved.items() if own[k].shape == v.shape}, strict=False)
    return model


def load_trained(path: Path) -> tuple[YOLOX, dict]:
    """学習済みの cap.pth から、モデルと、学習したときの条件を返す。"""
    saved = torch.load(path, map_location="cpu", weights_only=True)
    model = build_model(None, saved.get("size", "s"))
    model.load_state_dict(saved.pop("model"))
    return model, saved


def check_base(base: dict, kind: str, held: list[str]) -> None:
    """続きから学習してよいかを確かめる。元のモデルが見た試合では採点できない。"""
    if base["input"] != kind:
        raise ValueError(f"元のモデルと入力の作り方が違います: {base['input']} と {kind}")
    if seen := sorted(set(held) & set(base["games"])):
        raise ValueError(f"元のモデルが学習に使った試合では採点できません: {seen}")


def restored(xy, data, index):
    """採点の入力の位置を、学習データの画像（FULL 四方）の中の位置に戻す。"""
    return (xy - SIDE / 2) / (ZOOM * data["scales"][index][:, None]) + data["shifts"][index] + FULL / 2 - 0.5


@torch.no_grad()
def detect(model, data, size=16):
    """コマごとに、最も確かな検出を (x, y, 信頼度) で返す。位置は学習データの画像の中の px。"""
    model.eval()
    result = []
    for start in range(0, len(data["images"]), size):
        index = torch.arange(start, min(start + size, len(data["images"])), device=data["images"].device)
        images, _ = batch_of(data, index, False)
        with torch.autocast("cuda"):
            out = model(images)
        out = out.float()
        score = out[..., 4] * out[..., 5]
        best = score.argmax(1)
        rows = torch.arange(len(index), device=best.device)
        xy = restored(out[rows, best, :2], data, index)
        result += [(float(x), float(y), float(s)) for (x, y), s in zip(xy, score[rows, best])]
    return result


def evaluate(model, data) -> tuple[dict, list]:
    found = detect(model, data)
    truth = [tuple(c.tolist()) if has else None for c, has in zip(data["centers"].cpu(), data["caps"].cpu())]
    return {str(t): score_detections(truth, [[d] for d in found], t, RADIUS) for t in THRESHOLDS}, found


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", type=Path, default=ROOT / "analysis-workspace" / "cap-dataset")
    p.add_argument("--base", type=Path, help="続きから学習する cap.pth。既定は、YOLOX 公式の重み（models/yolox_<大きさ>.pth）から始める")
    p.add_argument("--lr", type=float, help="学習率の最大。既定は 0.01、--base を付けたときは 0.002")
    p.add_argument("--size", choices=tuple(SCALES), default="s")
    p.add_argument("--hold", nargs="*", default=[], help="学習に使わず、採点だけに使う試合の名前の先頭")
    p.add_argument("--input", choices=("rgb", "motion", "diff"), default="diff",
                   help="rgb=今のコマだけ、motion=3コマの明るさ、diff=今のコマと前後との差")
    p.add_argument("--stretch", action="store_true", help="縦横に引き伸ばした画像でも学習する")
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if not torch.cuda.is_available():
        p.error("学習には NVIDIA GPU が要ります")
    torch.manual_seed(args.seed)
    torch.backends.cudnn.benchmark = True
    torch.set_num_threads(4)

    paths = sorted(args.dataset.glob("*.npz"))
    held = [q for q in paths if any(q.stem.startswith(h) for h in args.hold)]
    if args.hold and not held:
        p.error(f"採点に使う試合がありません: {args.hold}")
    if len(held) == len(paths):
        p.error(f"学習に使う試合がありません: {args.dataset}")
    seen: list[str] = []
    if args.base:
        model, base = load_trained(args.base)
        try:
            check_base(base, args.input, [q.stem for q in held])
        except ValueError as exc:
            p.error(str(exc))
        args.size, seen = base.get("size", "s"), base["games"]
    else:
        model = build_model(ROOT / "models" / f"yolox_{args.size}.pth", args.size)
    model.cuda()
    games = [load(q, args.input) for q in paths if q not in held]
    data = {k: torch.cat([g[k] for g in games]).cuda() for k in TENSORS}
    data["kind"], data["stretch"] = args.input, args.stretch
    trained_on = sorted({*seen, *(g["game"] for g in games)})
    groups = [[], [], []]
    for m in model.modules():
        if isinstance(m, torch.nn.BatchNorm2d):
            groups[0].append(m.weight)
        elif isinstance(getattr(m, "weight", None), torch.nn.Parameter):
            groups[1].append(m.weight)
        if isinstance(getattr(m, "bias", None), torch.nn.Parameter):
            groups[2].append(m.bias)
    optimizer = torch.optim.SGD([{"params": groups[0] + groups[2]}, {"params": groups[1], "weight_decay": 5e-4}],
                                lr=0.01, momentum=0.9, nesterov=True)
    scaler = torch.amp.GradScaler("cuda")
    average = copy.deepcopy(model).eval()
    # 学習した回数を数えるだけの整数の値は平均しない
    kept, current = ([v for v in m.state_dict().values() if v.dtype.is_floating_point] for m in (average, model))
    count = len(data["images"])
    steps, step = args.epochs * (count // args.batch), 0
    peak = (args.lr or (0.002 if args.base else 0.01)) * args.batch / 16
    begun = time.time()
    for epoch in range(args.epochs):
        model.train()
        total = 0.0
        for index in torch.randperm(count, device="cuda")[:count // args.batch * args.batch].view(-1, args.batch):
            warm = min(1.0, (step + 1) / (0.08 * steps))
            for g in optimizer.param_groups:
                g["lr"] = peak * warm * (0.05 + 0.95 * (1 + math.cos(math.pi * step / steps)) / 2)
            images, labels = batch_of(data, index, True)
            with torch.autocast("cuda"):
                loss = model(images, labels)["total_loss"]
            optimizer.zero_grad()
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            step += 1
            decay = 0.998 * (1 - math.exp(-step / 200))
            with torch.no_grad():
                torch._foreach_lerp_(kept, current, 1 - decay)
            total += loss.detach()
        print(f"epoch {epoch + 1}/{args.epochs} loss {float(total) / (count // args.batch):.3f} "
              f"{time.time() - begun:.0f}s vram {torch.cuda.max_memory_allocated() / 2**30:.1f}GB", flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    torch.save({"model": average.state_dict(), "input": args.input, "size": args.size, "games": trained_on}, args.out / "cap.pth")
    del data
    report = {"input": args.input, "size": args.size, "stretch": args.stretch, "epochs": args.epochs, "seed": args.seed,
              "base": str(args.base) if args.base else None, "lr": peak, "trained_on": trained_on, "held": {}}
    for q in held:
        g = load(q, args.input)
        cuda = {k: g[k].cuda() for k in TENSORS} | {"kind": args.input}
        scores, found = evaluate(average, cuda)
        report["held"][q.stem] = {"scores": scores, "found": [
            {"frame": int(f), "pitch": str(pid), "cap": bool(c), "x": round(x + 0.0, 1), "y": round(y, 1), "score": round(s, 3)}
            for f, pid, c, (x, y, s) in zip(g["frames"], g["pitches"], g["caps"], found)]}
        print(q.stem, json.dumps(scores["0.3"]), json.dumps(scores["0.5"]), flush=True)
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
