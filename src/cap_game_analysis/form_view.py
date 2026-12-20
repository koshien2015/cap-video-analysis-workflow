"""form-view: 2つの組（球種など）のフォームを、映像と骨格で見比べるページを作る。

    form-view --out analysis-workspace/games/c1516   # reports/form-view.html

リリースの瞬間・腰の位置・胴の長さを揃える。
作業フォルダの pose.json と overlay.mp4 だけを使うので、元の試合動画は要らない。
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from .backends import KEYPOINT_NAMES, Person
from .config import ConfigError
from .console import tolerate_unprintable
from .evaluate import TruthError, read_events
from .form_report import build_rows
from .posetrack import PoseTrack, from_pose_json, joint, torso_length
from .render import EDGES
from .workspace import Workspace, read_json

BEFORE, AFTER = 30, 8
"""リリースの前後に見せるフレーム数"""
MIN_SCORE = 0.3
COLUMNS = 8
TILE = (320, 400)
SPAN = (4.0, 5.0)
"""切り出す幅と高さ（胴の長さ S の倍数）"""
ABOVE = 2.8
"""腰より上に取る高さ（S の倍数）"""


def _hip(person: Person | None) -> np.ndarray | None:
    left, right = (joint(person, n, MIN_SCORE) for n in ("left_hip", "right_hip"))
    return None if left is None or right is None else (left + right) / 2


def normalized_frames(track: PoseTrack, release: int, scale: float) -> list[list | None]:
    """リリースの BEFORE 前から AFTER 後まで。座標は腰を原点、胴の長さを 1 とする。"""
    people = {s.frame_index: s.person for s in track.samples}
    out: list[list | None] = []
    for index in range(release - BEFORE, release + AFTER + 1):
        person = people.get(index)
        hip = _hip(person)
        if hip is None:
            out.append(None)
            continue
        points = [joint(person, n, MIN_SCORE) for n in KEYPOINT_NAMES]
        out.append([None if p is None else [round(float(v), 3) for v in (p - hip) / scale] for p in points])
    return out


def crop(image: np.ndarray, centre: np.ndarray, scale: float) -> np.ndarray:
    """腰を基準に切り出す。画面の外は黒で埋める。"""
    sx, sy = TILE[0] / (SPAN[0] * scale), TILE[1] / (SPAN[1] * scale)
    matrix = np.array([[sx, 0, TILE[0] / 2 - centre[0] * sx], [0, sy, (ABOVE * scale - centre[1]) * sy]])
    return cv2.warpAffine(image, matrix, TILE, flags=cv2.INTER_AREA)


def write_sheet(ws: Workspace, pid: str, track: PoseTrack, start: int, release: int, scale: float) -> str:
    """1球分の画像を1枚に並べる。overlay.mp4 の k 番目は、元の動画の start + k のフレーム。"""
    first, last = release - BEFORE, release + AFTER
    hips = [h for s in track.samples if first <= s.frame_index <= last and (h := _hip(s.person)) is not None]
    centre = np.median(hips, axis=0)
    rows = (last - first) // COLUMNS + 1
    sheet = np.zeros((rows * TILE[1], COLUMNS * TILE[0], 3), np.uint8)
    video, found = cv2.VideoCapture(str(ws.pitch_dir(pid) / "overlay.mp4")), False
    try:
        for index in range(start, last + 1):
            ok, image = video.read()
            if not ok:
                break
            if index < first:
                continue
            row, column = divmod(index - first, COLUMNS)
            sheet[row * TILE[1]:(row + 1) * TILE[1], column * TILE[0]:(column + 1) * TILE[0]] = crop(image, centre, scale)
            found = True
    finally:
        video.release()
    if not found:
        raise TruthError(f"{pid} の overlay.mp4 が読めません（analyze-game を render まで実行してください）")
    path = ws.reports / "form-view" / f"{pid}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85]):
        raise TruthError(f"画像を書き出せません: {path}")
    return f"form-view/{pid}.jpg"


def write_view(ws: Workspace) -> tuple[Path, list[str]]:
    """ページの場所と、リリースか骨格が足りずに載せなかった球を返す。"""
    data = read_events(ws)
    starts = {e["pitch_id"]: e["start_frame"] for e in data["events"]}
    rows, skipped, fps = [], [], 30.0
    for r in build_rows(ws):
        pid, release = r["pitch_id"], r["release_frame"]
        pose = read_json(ws.pitch_dir(pid) / "pitcher.pose.json")
        track = from_pose_json(pose)
        scale = None if release is None else torso_length([s for s in track.samples if s.frame_index <= release], 0.5)
        frames = normalized_frames(track, release, scale) if scale else []
        if not any(frames):
            skipped.append(pid)
            continue
        fps = pose["meta"]["fps"]
        rows.append({"id": pid, "pitcher": r["pitcher"], "type": r["pitch_type"], "outcome": r["outcome"],
                     "group": r["group"], "hand": r["throwing_hand_estimate"], "frames": frames,
                     "sheet": write_sheet(ws, pid, track, starts[pid], release, scale)})
    if not rows:
        raise TruthError("見比べられる投球がありません")
    payload = {"rows": rows, "joints": KEYPOINT_NAMES, "fps": fps, "before": BEFORE, "after": AFTER, "tile": TILE,
               "columns": COLUMNS, "span": SPAN, "above": ABOVE,
               "edges": [e for e in EDGES if not any(n.endswith(("eye", "ear", "nose")) for n in e)]}
    template = Path(__file__).with_name("form_view.html").read_text(encoding="utf-8")
    page = template.replace("__TITLE__", html.escape(ws.root.name)).replace(
        "__DATA__", json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))
    path = ws.reports / "form-view.html"
    path.write_text(page, encoding="utf-8")
    return path, skipped


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="form-view", description="フォームを映像と骨格で見比べるページを作る")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    try:
        path, skipped = write_view(Workspace(p.parse_args(argv).out))
    except (TruthError, ConfigError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    if skipped:
        print(f"リリースか骨格が足りず載せなかった球: {', '.join(skipped)}")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
