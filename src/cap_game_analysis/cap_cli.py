"""track-cap: キャップの軌道を追い、正しく追えたかを人が確かめるページを作る。

    track-cap --video C1516.MP4 --out analysis-workspace/games/c1516   # reports/cap.html を作る
    track-cap --out analysis-workspace/games/c1516 --evaluate          # reports/cap-truth.csv を集計する

元の試合動画が要る（重ね描きの線が軌道に重なるので、overlay.mp4 は使わない）。
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .captrack import AFTER, BEFORE, CAPTRACK_VERSION, composite, track_cap
from .config import ConfigError, parse_config
from .console import tolerate_unprintable
from .evaluate import TruthError, read_events, true_pitch_ids
from .keyframes import home_direction
from .pitches import read_fixes, release_of
from .posetrack import from_pose_json, joint
from .video import VideoError, fingerprint, iter_frames, probe, write_jpeg
from .workspace import Workspace, read_json, write_json

ANSWERS = (("ok", "正しい"), ("partial", "途中まで正しい"), ("wrong", "違う"), ("invisible", "キャップが見えない"))

_PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>キャップの軌道: {title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 16px auto; max-width: 1100px; padding: 0 16px; background: #f6f6f6; color: #222; }}
header {{ position: sticky; top: 0; background: #f6f6f6; padding: 8px 0; }}
.row {{ background: #fff; margin: 12px 0; padding: 8px; border-radius: 6px; }}
.row.done {{ outline: 2px solid #0a6; }}
img {{ display: block; width: 100%; margin: 6px 0; }}
button {{ font: inherit; padding: 6px 12px; }}
button[aria-pressed=true] {{ background: #0a6; color: #fff; }}
</style></head><body>
<header><strong>{title}</strong>　{count} 球　確かめた数 <span id="progress">0</span> <button id="export">CSV を書き出す</button>
<div>白い点線のように写っているのがキャップ。赤い丸がその点線と重なっていれば「正しい」を押す。書き出した CSV は reports/cap-truth.csv という名前で置く。</div></header>
{rows}
<script>
const KEY = "cap:" + {key}, rows = [...document.querySelectorAll(".row")];
let state = {{}};
try {{ state = JSON.parse(localStorage.getItem(KEY) || "{{}}"); }} catch (e) {{}}
function paint() {{
  rows.forEach(r => {{
    const v = state[r.dataset.id];
    r.classList.toggle("done", Boolean(v));
    r.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.key === v)));
  }});
  document.getElementById("progress").textContent = rows.filter(r => state[r.dataset.id]).length;
}}
rows.forEach(r => r.addEventListener("click", e => {{
  const b = e.target.closest("button");
  if (!b) return;
  state = {{ ...state, [r.dataset.id]: b.dataset.key }};
  try {{ localStorage.setItem(KEY, JSON.stringify(state)); }} catch (e) {{}}
  paint();
}}));
document.getElementById("export").onclick = () => {{
  const lines = ["pitch_id,answer", ...rows.map(r => r.dataset.id + "," + (state[r.dataset.id] ?? ""))];
  const url = URL.createObjectURL(new Blob([lines.join("\\n") + "\\n"], {{ type: "text/csv" }}));
  Object.assign(document.createElement("a"), {{ href: url, download: {filename} }}).click();
}};
paint();
</script></body></html>
"""


def _track(ws: Workspace, pid: str, role: str):
    return from_pose_json(read_json(ws.pitch_dir(pid) / f"{role}.pose.json"))


def _windows(ws: Workspace, data: dict, direction: int | None) -> list[dict]:
    """キャップを追う球。リリースか打者側の人が取れない球は除く。"""
    result, fixes = [], read_fixes(ws, data["events"])
    for pid in true_pitch_ids(ws, data["events"]):
        pitcher, batter = _track(ws, pid, "pitcher"), _track(ws, pid, "batter")
        release = release_of(pitcher, direction, fixes.get(pid))
        boxes = [s.person.box for s in batter.samples if s.person is not None]
        if release.frame is None or not boxes:
            continue
        people = {s.frame_index - release.frame: s.person for s in pitcher.samples}
        hand = joint(people[0], f"{release.throwing_hand}_wrist", 0.0)
        result.append({"pid": pid, "release": release.frame, "hand": hand, "people": people,
                       "box": np.median(np.array(boxes), axis=0)})
    return sorted(result, key=lambda w: w["release"])


def _process(ws: Workspace, window: dict, frames: dict[int, np.ndarray], direction: int) -> None:
    track = track_cap(frames, window["hand"], direction, window["people"], window["box"])
    pid = window["pid"]
    write_json(ws.pitch_dir(pid) / "cap.json", {
        "captrack_version": CAPTRACK_VERSION, "release_frame": window["release"],
        "score": track and track.score, "runner_up": track and track.runner_up,
        "points": [{"frame_index": window["release"] + p.offset, **asdict(p)} for p in (track.points if track else ())],
    })
    image = composite(frames, track)
    x1, y1, x2, y2 = window["box"]
    h, xs = y2 - y1, (x1, x2, window["hand"][0])
    left, right = int(max(0, min(xs) - 0.7 * h)), int(min(image.shape[1], max(xs) + h))
    top, bottom = int(max(0, y1 - 0.6 * h)), int(min(image.shape[0], y2 + 0.3 * h))
    directory = ws.reports / "cap-tracks"
    directory.mkdir(parents=True, exist_ok=True)
    write_jpeg(directory / f"{pid}.jpg", image[top:bottom, left:right], 88)


def run(ws: Workspace, video: Path, log) -> Path:
    data = read_events(ws)
    if fingerprint(video) != data["video_id"]:
        raise VideoError(f"解析したときと違う動画です: {video}")
    used = {k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"}
    config = parse_config(used)
    direction = home_direction(config.roles)
    if direction is None:
        raise ConfigError("roles.pitcher_roi と roles.batter_roi が要ります")
    waiting, active = _windows(ws, data, direction), []
    done = [w["pid"] for w in waiting]
    for index, frame in iter_frames(probe(video), None, config.runtime.ffmpeg_threads):
        while waiting and index >= waiting[0]["release"] - BEFORE:
            active.append((waiting.pop(0), {}))
        for window, frames in active:
            frames[index - window["release"]] = frame
        while active and index >= active[0][0]["release"] + AFTER:
            window, frames = active.pop(0)
            _process(ws, window, frames, direction)
            log(f"cap: {window['pid']}")
        if not waiting and not active:
            break
    for window, frames in active:
        if len(frames) > BEFORE + 5:
            _process(ws, window, frames, direction)
    return _write_page(ws, data, [pid for pid in done if (ws.reports / "cap-tracks" / f"{pid}.jpg").is_file()])


def _write_page(ws: Workspace, data: dict, pids: list[str]) -> Path:
    buttons = "".join(f'<button data-key="{key}">{label}</button> ' for key, label in ANSWERS)
    rows = [f'<div class="row" data-id="{html.escape(pid)}"><strong>{html.escape(pid)}</strong>'
            f'<img src="cap-tracks/{html.escape(pid)}.jpg" loading="lazy" alt="">{buttons}</div>' for pid in pids]
    path = ws.reports / "cap.html"
    path.write_text(_PAGE.format(title=html.escape(ws.root.name), count=len(rows), rows="\n".join(rows),
                                 key=json.dumps(f"{data['video_id']}:{CAPTRACK_VERSION}"),
                                 filename=json.dumps(f"cap-truth-{ws.root.name}.csv")), encoding="utf-8")
    return path


def evaluate(ws: Workspace) -> Path:
    path = ws.reports / "cap-truth.csv"
    if not path.is_file():
        raise TruthError(f"軌道の正誤がありません: {path}")
    with path.open(encoding="utf-8-sig", newline="") as f:
        answers = {r["pitch_id"]: r["answer"] for r in csv.DictReader(f) if r["answer"]}
    unknown = set(answers.values()) - {key for key, _ in ANSWERS}
    if unknown:
        raise TruthError(f"知らない答えがあります: {', '.join(sorted(unknown))}")
    pitches = {}
    for pid, answer in answers.items():
        cap = read_json(ws.pitch_dir(pid) / "cap.json")
        if cap is None:
            raise TruthError(f"{pid} の軌道がありません（別の実行の CSV では？）")
        pitches[pid] = {"answer": answer, "score": cap["score"], "runner_up": cap["runner_up"], "points": len(cap["points"])}
    result = ws.reports / "cap-evaluation.json"
    write_json(result, {"captrack_version": CAPTRACK_VERSION, "labelled": len(pitches),
                        **{key: sum(p["answer"] == key for p in pitches.values()) for key, _ in ANSWERS},
                        "pitches": pitches})
    return result


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="track-cap", description="キャップの軌道を追い、正誤を確かめるページを作る")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    p.add_argument("--video", type=Path, help="元の試合動画（--evaluate では不要）")
    p.add_argument("--evaluate", action="store_true", help="reports/cap-truth.csv を集計する")
    args = p.parse_args(argv)
    if not args.evaluate and args.video is None:
        p.error("--video が要ります")
    ws = Workspace(args.out)
    try:
        print(evaluate(ws) if args.evaluate else
              run(ws, args.video, lambda m: print(m, file=sys.stderr, flush=True)))
        return 0
    except (TruthError, ConfigError, VideoError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
