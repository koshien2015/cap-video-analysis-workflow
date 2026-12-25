"""label-release: リリースの正解をコマ送りで付け、自動の候補とのずれを出す。

    label-release --out analysis-workspace/games/c1516              # reports/release.html を作る
    label-release --out analysis-workspace/games/c1516 --evaluate   # reports/release-truth.csv と比べる
    label-release --out analysis-workspace/games/c1516 --fix pitch-0010  # reports/release-fix.html を作る（コマを直す）

作業フォルダの pose.json と overlay.mp4 だけを使うので、元の試合動画は要らない。
答えが引きずられないよう、正解付けのページには自動の候補を表示しない。
直すページで書き出す release-fixes.csv は、正解の release-truth.csv と違って集計に使う。自動の候補と基準を揃えるため、
「手を離れた最初のコマ」ではなく「腕が前へ伸び切ったコマ」を選ぶ。
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from statistics import median

import cv2

from .config import ConfigError, parse_config
from .console import tolerate_unprintable
from .evaluate import NOT_VISIBLE, TruthError, read_events, read_release_frames
from .inputs import true_pitch_ids
from .keyframes import KEYFRAMES_VERSION, Release, find_release, home_direction
from .pitches import read_fixes
from .posetrack import PoseTrack, from_pose_json
from .video import VideoError, write_jpeg
from .workspace import Workspace, read_json, write_json

BEFORE, AFTER, WITHOUT_CANDIDATE = 14, 10, 40
TILE_HEIGHT = 300

_PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>{heading}: {title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 16px; background: #f6f6f6; color: #222; }}
header {{ position: sticky; top: 0; background: #f6f6f6; padding: 8px 0; z-index: 1; }}
.row {{ background: #fff; margin: 12px 0; padding: 8px; border-radius: 6px; }}
.row.done {{ outline: 2px solid #0a6; }}
.strip {{ display: flex; gap: 4px; overflow-x: auto; }}
.strip button {{ padding: 2px; border: 3px solid transparent; background: none; cursor: pointer; flex: none; }}
.strip img {{ display: block; height: {height}px; }}
.strip button.auto {{ border: 3px dashed #06c; }}
button[aria-pressed=true] {{ border-color: #d00 !important; }}
</style></head><body>
<header><strong>{title}</strong>　{count} 球　付けた数 <span id="progress">0</span>
<button id="export">CSV を書き出す</button>
<div>{guide}</div></header>
{rows}
<script>
const KEY = {key};
let state = {saved};
try {{ if (KEY) state = JSON.parse(localStorage.getItem(KEY) || "{{}}"); }} catch (e) {{}}
const rows = [...document.querySelectorAll(".row")];
function paint() {{
  rows.forEach(row => {{
    const value = state[row.dataset.id];
    row.classList.toggle("done", value !== undefined);
    row.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.frame === value)));
  }});
  document.getElementById("progress").textContent = rows.filter(r => state[r.dataset.id] !== undefined).length;
}}
rows.forEach(row => row.addEventListener("click", e => {{
  const button = e.target.closest("button");
  if (!button) return;
  state = {{ ...state, [row.dataset.id]: button.dataset.frame }};
  try {{ if (KEY) localStorage.setItem(KEY, JSON.stringify(state)); }} catch (e) {{}}
  paint();
}}));
document.getElementById("export").addEventListener("click", () => {{
  const shown = rows.map(r => r.dataset.id), ids = KEY ? shown : [...new Set([...Object.keys(state), ...shown])].sort();
  const lines = ["pitch_id,release_frame", ...ids.map(id => id + "," + (state[id] ?? ""))];
  const url = URL.createObjectURL(new Blob([lines.join("\\n") + "\\n"], {{ type: "text/csv" }}));
  Object.assign(document.createElement("a"), {{ href: url, download: {filename} }}).click();
}});
paint();
rows.forEach(row => {{
  const strip = row.querySelector(".strip"), at = strip.querySelector("[aria-pressed=true]") ?? strip.querySelector(".auto");
  if (at) strip.scrollLeft = at.offsetLeft - strip.offsetLeft - strip.clientWidth / 2;
}});
</script></body></html>
"""


def _spread(items: list[str], limit: int) -> list[str]:
    """試合の全体から均等に選ぶ。"""
    if len(items) <= limit:
        return items
    return [items[i * len(items) // limit] for i in range(limit)]


def _track(ws: Workspace, pid: str) -> PoseTrack:
    return from_pose_json(read_json(ws.pitch_dir(pid) / "pitcher.pose.json"))


def _direction(ws: Workspace) -> int | None:
    used = {k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"}
    return home_direction(parse_config(used).roles)


def _range(release: Release, event: dict) -> tuple[int, int]:
    start, end = event["start_frame"], event["end_frame"]
    if release.frame is None:
        return max(start, end - WITHOUT_CANDIDATE), end
    return max(start, release.frame - BEFORE), min(end, release.frame + AFTER + 1)


def _crop(track: PoseTrack, first: int, last: int, shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    """投手の枠。離れたキャップも写るよう、周りに余白を付ける。"""
    height, width = shape[:2]
    boxes = [s.person.box for s in track.samples if s.person is not None and first <= s.frame_index < last]
    if not boxes:
        return 0, 0, width, height
    x1, y1 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x2, y2 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    margin = 0.15 * (y2 - y1)
    return (max(0, int(x1 - margin)), max(0, int(y1 - margin)),
            min(width, int(x2 + margin)), min(height, int(y2 + margin / 2)))


def _write_tiles(ws: Workspace, pid: str, track: PoseTrack, event: dict, first: int, last: int) -> tuple[list[int], int]:
    """書いたコマの番号と、表示するときの幅を返す。overlay.mp4 の k 番目は、元の動画の start_frame + k のフレーム。"""
    video = cv2.VideoCapture(str(ws.pitch_dir(pid) / "overlay.mp4"))
    directory = ws.reports / "release-tiles" / pid
    directory.mkdir(parents=True, exist_ok=True)
    written, width = [], 0
    try:
        for index in range(event["start_frame"], last):
            ok, image = video.read()
            if not ok:
                break
            if index < first:
                continue
            x1, y1, x2, y2 = _crop(track, first, last, image.shape)
            tile = image[y1:y2, x1:x2]
            scale = TILE_HEIGHT * 1.5 / tile.shape[0]
            tile = cv2.resize(tile, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            write_jpeg(directory / f"{index}.jpg", tile, 85)
            written.append(index)
            width = round(tile.shape[1] * TILE_HEIGHT / tile.shape[0])
    finally:
        video.release()
    if not written:
        raise TruthError(f"{pid} の overlay.mp4 が読めません（analyze-game を render まで実行してください）")
    return written, width


def _row(ws: Workspace, pid: str, track: PoseTrack, event: dict, span: tuple[int, int], other: tuple[str, str],
         auto: int | None = None) -> str:
    """other は、コマを選ばないときのボタンの (値, 表示)。"""
    marks, (frames, width) = {auto: ' class="auto"'}, _write_tiles(ws, pid, track, event, *span)
    tiles = "".join(
        f'<button data-frame="{i}"{marks.get(i, "")}>'
        f'<img src="release-tiles/{html.escape(pid)}/{i}.jpg" width="{width}" loading="lazy" alt="">{i}</button>'
        for i in frames)
    return (f'<div class="row" data-id="{html.escape(pid)}"><strong>{html.escape(pid)}</strong>'
            f'　<button data-frame="{other[0]}">{other[1]}</button><div class="strip">{tiles}</div></div>')


def write_page(ws: Workspace, limit: int) -> Path:
    data, direction = read_events(ws), _direction(ws)
    events = {e["pitch_id"]: e for e in data["events"]}
    rows = []
    for pid in _spread(true_pitch_ids(ws, data["events"]), limit):
        track = _track(ws, pid)
        rows.append(_row(ws, pid, track, events[pid], _range(find_release(track, direction), events[pid]),
                         (NOT_VISIBLE, "分からない")))
    path = ws.reports / "release.html"
    path.write_text(_PAGE.format(
        heading="リリースの正解付け", title=html.escape(ws.root.name), count=len(rows), rows="\n".join(rows),
        guide="キャップが手を離れた最初のコマを押す。見えないときは「分からない」を押す。書き出した release-truth.csv は reports/ に置く。",
        key=json.dumps(f'release:{data["video_id"]}'), saved="{}",
        filename=json.dumps("release-truth.csv"), height=TILE_HEIGHT), encoding="utf-8")
    return path


def write_fix_page(ws: Workspace, pids: list[str]) -> Path:
    """自動の候補が大きく外れた球のために、区間の全部のコマを並べる。"""
    data, direction = read_events(ws), _direction(ws)
    events, saved = {e["pitch_id"]: e for e in data["events"]}, read_fixes(ws, data["events"])
    unknown = [pid for pid in pids if pid not in events]
    if unknown:
        raise TruthError(f"候補に無い区間です: {', '.join(unknown)}")
    rows = []
    for pid in dict.fromkeys(pids):
        track, event = _track(ws, pid), events[pid]
        rows.append(_row(ws, pid, track, event, (event["start_frame"], event["end_frame"]),
                         ("", "自動の候補に戻す"), find_release(track, direction).frame))
    path = ws.reports / "release-fix.html"
    path.write_text(_PAGE.format(
        heading="リリースのコマを直す", title=html.escape(ws.root.name), count=len(rows), rows="\n".join(rows),
        guide="投げる腕が前へ伸び切ったコマを押す。青い点線は自動の候補。書き出した release-fixes.csv は reports/ に置き、集計をやり直す。",
        key="null", saved=json.dumps({pid: str(frame) for pid, frame in saved.items()}),
        filename=json.dumps("release-fixes.csv"), height=TILE_HEIGHT), encoding="utf-8")
    return path


def read_release_truth(path: Path) -> dict[str, int]:
    if not path.is_file():
        raise TruthError(f"リリースの正解がありません: {path}")
    return read_release_frames(path)


def evaluate_release(ws: Workspace) -> Path:
    truth, direction = read_release_truth(ws.reports / "release-truth.csv"), _direction(ws)
    unknown = set(truth) - {e["pitch_id"] for e in read_events(ws)["events"]}
    if unknown:
        raise TruthError(f"候補に無い区間の正解があります: {', '.join(sorted(unknown)[:5])}")
    found = {pid: find_release(_track(ws, pid), direction) for pid in truth}
    errors = {pid: found[pid].frame - frame for pid, frame in truth.items() if found[pid].frame is not None}
    sizes = [abs(e) for e in errors.values()]
    path = ws.reports / "release-evaluation.json"
    write_json(path, {
        "keyframes_version": KEYFRAMES_VERSION,
        "labelled": len(truth),
        "detected": len(errors),
        "median_signed_error": median(errors.values()) if errors else None,
        "max_error": max(sizes, default=None),
        # 候補が出なかった球も分母に入れる
        "within_1": round(sum(s <= 1 for s in sizes) / len(truth), 4) if truth else None,
        "within_2": round(sum(s <= 2 for s in sizes) / len(truth), 4) if truth else None,
        "pitches": {pid: {"truth": frame, "auto": found[pid].frame, "error": errors.get(pid),
                          "confidence": found[pid].confidence, "reason": found[pid].reason}
                    for pid, frame in truth.items()},
    })
    return path


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="label-release", description="リリースの正解付けと評価")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    p.add_argument("--limit", type=int, default=20, help="正解を付ける球数。全体から均等に選ぶ（既定: 20）")
    what = p.add_mutually_exclusive_group()
    what.add_argument("--evaluate", action="store_true", help="reports/release-truth.csv と比べる")
    what.add_argument("--fix", nargs="+", metavar="PITCH_ID", help="自動の候補が外れた球のコマを直すページを作る")
    args = p.parse_args(argv)
    if args.limit < 1:
        p.error("--limit は1以上にしてください")
    ws = Workspace(args.out)
    try:
        print(evaluate_release(ws) if args.evaluate else write_fix_page(ws, args.fix) if args.fix else write_page(ws, args.limit))
        return 0
    except (TruthError, ConfigError, VideoError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
