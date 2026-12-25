"""読み取ったキャップの位置（cap-points.csv）から、キャップ検出モデルの学習データを作る。

    cap-dataset --video C1516.MP4 --out analysis-workspace/games/c1516 --dataset analysis-workspace/cap-dataset

キャップは 1920x1080 の映像でも 5〜10px しかない。画面全体を縮めると消えるので、ホームベースの周りを原寸で切り出す。
1件に前・今・次の3コマを入れる。止まった白い物（靴や服の文字）と区別する手がかりになるため。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable, Sequence

import cv2
import numpy as np

from .config import ConfigError, MarksConfig
from .console import tolerate_unprintable
from .course import read_points
from .course_rows import marks_of
from .evaluate import TruthError, read_events
from .pitches import game_config, iter_pitches
from .video import VideoError, fingerprint, iter_picked, probe
from .workspace import Workspace, write_json

DATASET_VERSION = "cap-dataset/0.1"
REGION = 448
"""検出する範囲の一辺（元の動画の px）。読み取った1,356点がすべて入る大きさ"""
ABOVE = 0.75
"""範囲のうち、ベースより上に取る割合"""
MARGIN = 48
"""学習のときに範囲をずらすための余白"""
BEFORE_RELEASE, NEGATIVE_STEP, NEGATIVES = 12, 6, 3
"""キャップが無いコマは、リリースのこれだけ前から、この間隔で選ぶ（30fps のコマ数）"""
PATCH = 48
MAX_OFFSET_PX = 8
MIN_CHANGE = 20

Detection = tuple[float, float, float]
"""x, y, 信頼度"""


def region_origin(marks: MarksConfig, size: tuple[int, int]) -> tuple[int, int]:
    width, height = size
    (x0, y0), (x1, y1) = marks.plate
    return round((x0 + x1) / 2 * width - REGION / 2), round((y0 + y1) / 2 * height - REGION * ABOVE)


def crop(frame: np.ndarray, x: int, y: int, side: int) -> np.ndarray:
    """画面の外にはみ出た分は黒で埋める。"""
    result = np.zeros((side, side, 3), np.uint8)
    height, width = frame.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(width, x + side), min(height, y + side)
    if x0 < x1 and y0 < y1:
        result[y0 - y:y1 - y, x0 - x:x1 - x] = frame[y0:y1, x0:x1]
    return result


def box_size(before: np.ndarray, now: np.ndarray, after: np.ndarray) -> tuple[int, int] | None:
    """画像の中央にあるキャップの幅と高さ。前後のコマの両方と違う画素の塊から測る。"""
    center = now.shape[0] // 2
    current = now.astype(np.int16)
    change = np.minimum(np.abs(current - before).max(axis=2), np.abs(current - after).max(axis=2)).astype(np.float32)
    change = cv2.GaussianBlur(change, (3, 3), 0)
    peak = float(change[center - MAX_OFFSET_PX:center + MAX_OFFSET_PX + 1, center - MAX_OFFSET_PX:center + MAX_OFFSET_PX + 1].max())
    if peak < MIN_CHANGE:
        return None
    count, _, stats, middles = cv2.connectedComponentsWithStats((change > 0.4 * peak).astype(np.uint8))
    distances = [float(np.hypot(*(middles[i] - center))) for i in range(1, count)]
    nearest = int(np.argmin(distances))
    if distances[nearest] > MAX_OFFSET_PX:
        return None
    return int(stats[nearest + 1][2]), int(stats[nearest + 1][3])


def negative_frames(release: int, start: int, pace: float) -> list[int]:
    """投げる前で、ベースの周りにキャップが無いコマ。"""
    frames = [release - round((BEFORE_RELEASE + NEGATIVE_STEP * i) * pace) for i in range(NEGATIVES)]
    return [f for f in frames if f > start + round(pace)]


def score_detections(truth: Sequence[tuple[float, float] | None], found: Sequence[Sequence[Detection]],
                     threshold: float, radius: float) -> dict:
    """1コマに1個だけ選ぶ使い方に合わせ、最も確かな検出だけを採点する。"""
    hit = wrong = missed = false_alarm = 0
    errors = []
    for position, detections in zip(truth, found, strict=True):
        best = max((d for d in detections if d[2] >= threshold), key=lambda d: d[2], default=None)
        if position is None:
            false_alarm += best is not None
        elif best is None:
            missed += 1
        elif (error := float(np.hypot(best[0] - position[0], best[1] - position[1]))) <= radius:
            hit += 1
            errors.append(error)
        else:
            wrong += 1
    caps = sum(p is not None for p in truth)
    return {"caps": caps, "hit": hit, "wrong": wrong, "missed": missed, "empty": len(truth) - caps,
            "false_alarm": false_alarm, "median_error_px": round(float(np.median(errors)), 2) if errors else None}


def build(ws: Workspace, video: Path, dataset: Path, log: Callable[[str], None]) -> Path:
    marks, points = marks_of(ws), read_points(ws.reports / "cap-points.csv")
    video_id = fingerprint(video)
    if video_id != read_events(ws)["video_id"]:
        raise VideoError(f"解析したときと違う動画です: {video}")
    info = probe(video)
    pace = info.fps / 30
    step = max(1, round(pace))
    targets: dict[int, tuple[str, tuple[float, float] | None]] = {
        f: (pid, xy) for pid, own in points.items() for f, xy in own.items()}
    for p in iter_pitches(ws):
        if p.release.frame is not None:
            for f in negative_frames(p.release.frame, p.start_frame, pace):
                targets.setdefault(f, (p.pitch_id, None))
    targets = {f: t for f, t in targets.items() if step <= f < info.frame_count - step}

    left, top = region_origin(marks, (info.width, info.height))
    origin, side = (left - MARGIN, top - MARGIN), REGION + 2 * MARGIN
    wanted = {f + d for f in targets for d in (-step, 0, step)}
    frames: dict[int, np.ndarray] = {}
    sizes: dict[int, tuple[int, int] | None] = {}
    patches: dict[int, dict[int, np.ndarray]] = {}
    for index, frame in iter_picked(info, wanted, game_config(ws).runtime.ffmpeg_threads):
        frames[index] = crop(frame, *origin, side)
        for f in (index - step, index, index + step):
            if f in targets and (xy := targets[f][1]) is not None:
                patches.setdefault(f, {})[index] = crop(frame, round(xy[0]) - PATCH, round(xy[1]) - PATCH, 2 * PATCH + 1)
        if (own := patches.pop(index - step, None)) is not None:
            sizes[index - step] = box_size(*(own[index - step + d] for d in (-step, 0, step)))

    order = sorted(targets)
    caps = np.array([targets[f][1] is not None for f in order])
    centers = np.array([targets[f][1] or (np.nan, np.nan) for f in order], dtype=np.float32) - np.array(origin, np.float32)
    dataset.mkdir(parents=True, exist_ok=True)
    path = dataset / f"{ws.root.name}.npz"
    np.savez(path, images=np.stack([[frames[f + d] for d in (-step, 0, step)] for f in order]), frames=np.array(order),
             pitches=np.array([targets[f][0] for f in order]), has_cap=caps, centers=centers, origin=np.array(origin),
             sizes=np.array([sizes.get(f) or (0, 0) for f in order], dtype=np.float32))
    unknown = sum(sizes.get(f) is None for f, c in zip(order, caps) if c)
    write_json(dataset / f"{ws.root.name}.json", {
        "dataset_version": DATASET_VERSION, "video_id": video_id, "fps": info.fps, "step": step, "region": REGION, "margin": MARGIN,
        "caps": int(caps.sum()), "empty": int((~caps).sum()), "size_unknown": unknown})
    log(f"{ws.root.name}: キャップ {int(caps.sum())}枚（大きさ不明 {unknown}枚）、キャップなし {int((~caps).sum())}枚")
    return path


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="cap-dataset", description="キャップ検出モデルの学習データを作る")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    p.add_argument("--video", required=True, type=Path, help="元の試合動画")
    p.add_argument("--dataset", required=True, type=Path, help="学習データの置き場所（試合ごとに1ファイル）")
    args = p.parse_args(argv)
    try:
        print(build(Workspace(args.out), args.video, args.dataset, lambda m: print(m, file=sys.stderr, flush=True)))
        return 0
    except (TruthError, ConfigError, VideoError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
