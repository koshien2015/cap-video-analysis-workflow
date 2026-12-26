"""track-cap: キャップの軌道を追い、正しく追えたかを人が確かめるページを作る。

    track-cap --video C1516.MP4 --out analysis-workspace/games/c1516   # reports/cap.html を作る
    track-cap --out analysis-workspace/games/c1516 --evaluate          # reports/cap-truth.csv を集計する

--detector に学習したモデル（ONNX）を渡すと、ホームベース付近はモデルで求め、位置を reports/cap-auto.csv に書く。
捕手が捕ったコマも求め、reports/catch.json に書く。
軌道が決まらない球は書かずに知らせる。その球だけ、cap-sheet --missing で画像にして人か AI が読む。

元の試合動画が要る（1球ごとの動画は圧縮し直していて、小さなキャップがつぶれるため）。
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .backends import BackendError, PoseBackend, build_backend
from .camera import solve_camera
from .cap_dataset import region_of
from .cap_detector import DETECTOR_VERSION, Detector, YoloxCapDetector, candidates, locate, plate_path
from .cap_review import view_of, write_frames, write_index
from .captrack import AFTER, BEFORE, CAPTRACK_VERSION, CapPoint, CapTrack, composite, foreground, track_cap
from .catch import CATCH_VERSION, SEARCH_LAST, extend, observe, write_catches
from .config import ConfigError, RuntimeConfig, digest, parse_config
from .console import tolerate_unprintable
from .course import AUTO_POINTS, FIELDS
from .course_rows import marks_of
from .evaluate import TruthError, read_events
from .inputs import load_video, true_pitch_ids
from .keyframes import home_direction
from .pipeline import Tick, no_tick
from .pitches import game_config, read_fixes, release_of
from .posetrack import from_pose_json, joint
from .video import VideoError, fingerprint, iter_picked, probe, write_jpeg
from .workspace import Workspace, read_json, write_json

STAGE = "cap"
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


def _joined(track: CapTrack | None, plate: dict[int, tuple[float, float]]) -> CapTrack | None:
    """手元は差分で追った点、ベース付近はモデルの点を使う。"""
    if not plate:
        return track
    near = tuple(p for p in (track.points if track else ()) if p.offset < min(plate))
    return CapTrack(near + tuple(CapPoint(k, x, y, 0) for k, (x, y) in sorted(plate.items())),
                    track.score if track else 0.0, track.runner_up if track else 0.0)


def _process(ws: Workspace, window: dict, frames: dict[int, np.ndarray], direction: int,
             plate: dict[int, tuple[float, float]] | None = None) -> None:
    masks = foreground(frames)
    track = track_cap(frames, window["hand"], direction, window["people"], window["box"], masks)
    if plate is not None:
        track = _joined(track, plate)
    pid = window["pid"]
    write_json(ws.pitch_dir(pid) / "cap.json", {
        "captrack_version": CAPTRACK_VERSION, "detector": None if plate is None else DETECTOR_VERSION, "plate_found": bool(plate),
        "release_frame": window["release"],
        "score": track and track.score, "runner_up": track and track.runner_up,
        "points": [{"frame_index": window["release"] + p.offset, **asdict(p)} for p in (track.points if track else ())],
    })
    image = composite(frames, track, masks)
    x1, y1, x2, y2 = window["box"]
    h, xs = y2 - y1, (x1, x2, window["hand"][0])
    left, right = int(max(0, min(xs) - 0.7 * h)), int(min(image.shape[1], max(xs) + h))
    top, bottom = int(max(0, y1 - 0.6 * h)), int(min(image.shape[0], y2 + 0.3 * h))
    directory = ws.reports / "cap-tracks"
    directory.mkdir(parents=True, exist_ok=True)
    write_jpeg(directory / f"{pid}.jpg", image[top:bottom, left:right], 88)


def _write_points(path: Path, points: dict[str, dict[int, tuple[float, float]]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([FIELDS, *((pid, frame, x, y) for pid, own in sorted(points.items()) for frame, (x, y) in sorted(own.items()))])


def run(ws: Workspace, video: Path, log, detector: Detector | None = None, tick: Tick = no_tick, pose: PoseBackend | None = None) -> Path:
    """pose を渡すと、捕球のコマも求める。"""
    data = read_events(ws)
    if fingerprint(video) != data["video_id"]:
        raise VideoError(f"解析したときと違う動画です: {video}")
    used = {k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"}
    config = parse_config(used)
    direction = home_direction(config.roles)
    if direction is None:
        raise ConfigError("roles.pitcher_roi と roles.batter_roi が要ります")
    info = probe(video)
    # 位置の指定が無ければ、動画を読む前に止める
    region = region_of(marks_of(ws), (info.width, info.height)) if detector else None
    marks = game_config(ws).marks
    view = marks and view_of(marks, info.width, info.height)
    found: dict[str, dict[int, tuple[float, float]]] = {}
    cut: dict[str, dict] = {}
    catches: dict[str, int] = {}
    behind: list[float] = []
    camera = solve_camera(marks, (info.width, info.height)) if marks and detector and pose else None
    pace = info.fps / 30
    after = max(AFTER, round(SEARCH_LAST * pace) + max(1, round(pace))) if camera else AFTER
    finished = 0

    def process(window: dict, frames: dict[int, np.ndarray]) -> None:
        nonlocal finished
        if view:
            pid, release = window["pid"], window["release"]
            cut[pid] = {"release": release, "frames": write_frames(ws, pid, release, frames, view, info.fps)}
        plate = None
        if detector and region:
            if camera and pose and view:
                seen = candidates(frames, region, info.fps, detector, SEARCH_LAST)
                plate = plate_path(seen, info.fps)
                caught = observe(frames, view, extend(plate, seen, max(1, round(pace))), info.fps, pose, camera)
                if caught.offset is not None:
                    catches[window["pid"]] = window["release"] + caught.offset
                if caught.behind_m is not None:
                    behind.append(caught.behind_m)
            else:
                plate = locate(frames, region, info.fps, detector)
        if plate:
            found[window["pid"]] = {window["release"] + k: at for k, at in plate.items()}
        _process(ws, window, {k: f for k, f in frames.items() if k <= AFTER}, direction, plate)
        log(f"cap: {window['pid']}")
        finished += 1
        tick("cap", finished, len(done))

    waiting, active = _windows(ws, data, direction), []
    done = [w["pid"] for w in waiting]
    tick("cap", 0, len(done))
    wanted = {w["release"] + k for w in waiting for k in range(-BEFORE, after + 1)}
    for index, frame in iter_picked(info, wanted, config.runtime.ffmpeg_threads):
        while waiting and index >= waiting[0]["release"] - BEFORE:
            active.append((waiting.pop(0), {}))
        for window, frames in active:
            frames[index - window["release"]] = frame
        while active and index >= active[0][0]["release"] + after:
            window, frames = active.pop(0)
            process(window, frames)
        if not waiting and not active:
            break
    for window, frames in active:
        if len(frames) > BEFORE + 5:
            process(window, frames)
    if view:
        write_index(ws, view, cut)
    if detector:
        _write_points(ws.reports / AUTO_POINTS, found)
        unknown = [pid for pid in done if pid not in found]
        log(f"ベース付近の軌道: {len(found)}/{len(done)}球" + (f"。決まらなかった球: {', '.join(unknown)}" if unknown else ""))
    if camera:
        write_catches(ws, catches, behind)
        log(f"捕球のコマ: {len(catches)}/{len(done)}球")
    return _write_page(ws, data, [pid for pid in done if (ws.reports / "cap-tracks" / f"{pid}.jpg").is_file()])


def _tracked_key(ws: Workspace, model: Path) -> str:
    found = model.stat() if model.is_file() else None
    return digest([CAPTRACK_VERSION, DETECTOR_VERSION, CATCH_VERSION, ws.stage_digest("verify"), game_config(ws).marks,
                   found and [found.st_size, found.st_mtime_ns]])


def needs_tracking(ws: Workspace, model: Path) -> bool:
    """今の判定、位置、モデルでは、まだ軌道を求めていないか。投手板とベースの位置が無ければ、求められないので False。"""
    return game_config(ws).marks is not None and ws.stage_digest(STAGE) != _tracked_key(ws, model)


def track_game(ws: Workspace, model: Path, log, tick: Tick) -> Path:
    """アプリから、登録した動画で軌道を求める。モデルが無ければ、読み取る画像だけを用意する。"""
    video = load_video(ws)
    if video is None or not Path(video.path).is_file():
        raise VideoError(f"{ws.root.name} の動画が見つかりません。設定の画面で選び直してください")
    marks_of(ws)
    key, started = _tracked_key(ws, model), time.perf_counter()
    config, found = game_config(ws), model.is_file()
    page = run(ws, Path(video.path), log, YoloxCapDetector(model, config.runtime) if found else None, tick,
               build_backend(config.models, config.runtime) if found else None)
    ws.mark_stage(STAGE, key, {"seconds": round(time.perf_counter() - started, 2)})
    return page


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
    p.add_argument("--detector", type=Path, help="キャップ検出モデル（ONNX）。渡すとベース付近の位置を reports/cap-auto.csv に書く")
    p.add_argument("--device", default="cpu", help="モデルの実行先（cpu / cuda）")
    p.add_argument("--evaluate", action="store_true", help="reports/cap-truth.csv を集計する")
    args = p.parse_args(argv)
    if not args.evaluate and args.video is None:
        p.error("--video が要ります")
    ws = Workspace(args.out)
    try:
        if args.evaluate:
            print(evaluate(ws))
            return 0
        runtime = RuntimeConfig(device=args.device)
        detector = YoloxCapDetector(args.detector, runtime) if args.detector else None
        pose = build_backend(game_config(ws).models, runtime) if detector else None
        print(run(ws, args.video, lambda m: print(m, file=sys.stderr, flush=True), detector, pose=pose))
        return 0
    except (TruthError, ConfigError, VideoError, BackendError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
