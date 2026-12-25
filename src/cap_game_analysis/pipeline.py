"""工程の段取り: detect（投球候補）→ pose（姿勢推定と投球の判定）→ render（1球ごとの動画）。

どの工程も動画を先頭から1回だけ順に読む。区間の外のフレームは読み飛ばすだけで推論しない。
"""

from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterator

import cv2
import numpy as np

from .activity import Candidate, activity_series, find_candidates
from .backends import PoseBackend
from .clips import BURNED, CLIP
from .config import GameConfig, digest
from .keyframes import KEYFRAMES_VERSION, find_release, home_direction
from .posetrack import PoseSample, PoseTrack, from_pose_json, to_pose_json
from .render import OTHER_COLOR, ROLE_COLORS, VideoSink, draw_header, draw_person
from .roles import ROLES, IouTracker, RoleAssigner
from .swing import SWING_VERSION, judge_swing
from .verify import verify
from .video import VideoInfo, iter_frames, write_jpeg
from .workspace import Workspace, read_json, write_json

ANALYSIS_VERSION = "game-analysis/0.1"
RENDER_VERSION = "clip/0.1"
"""0.1 から、動画には骨格を描き込まない"""
Log = Callable[[str], None]
Tick = Callable[[str, int, int], None]
"""進み具合（工程、済んだ数、全体の数）の届け先"""
TICK_FRAMES = 300


def no_tick(stage: str, done: int, total: int) -> None:
    pass


@dataclass(frozen=True)
class StageResult:
    stage: str
    skipped: bool
    seconds: float
    detail: dict


def pitch_id(index: int) -> str:
    return f"pitch-{index + 1:04d}"


def _candidates(ws: Workspace) -> list[Candidate]:
    data = read_json(ws.detection / "candidates.json")
    return [Candidate(**c) for c in data["candidates"]]


def _detect_key(video_id: str, config: GameConfig) -> str:
    return digest([ANALYSIS_VERSION, video_id, config.activity, config.activity_roi])


def _verify_key(ws: Workspace, config: GameConfig) -> str:
    return digest([ANALYSIS_VERSION, ws.stage_digest("pose"), config.verify, KEYFRAMES_VERSION, SWING_VERSION])


def _render_key(ws: Workspace, only_pitches: bool) -> str:
    return digest([ANALYSIS_VERSION, RENDER_VERSION, ws.stage_digest("verify"), only_pitches])


def stale_stages(ws: Workspace, video_id: str, config: GameConfig) -> list[str]:
    """この設定で実行すると、やり直しになる工程。前の工程をやり直せば、その後も全部やり直しになる。"""
    keys = {"detect": _detect_key(video_id, config), "pose": _pose_key(ws, config), "verify": _verify_key(ws, config),
            "render": _render_key(ws, False)}
    stages = list(keys)
    first = next((i for i, s in enumerate(stages) if ws.stage_digest(s) != keys[s]), len(stages))
    return stages[first:]


def _ticking(frames: Iterator[tuple[int, np.ndarray]], total: int, tick: Tick) -> Iterator[np.ndarray]:
    for index, frame in frames:
        if index % TICK_FRAMES == 0:
            tick("detect", index, total)
        yield frame


def run_detect(info: VideoInfo, video_id: str, config: GameConfig, ws: Workspace, log: Log, tick: Tick = no_tick) -> StageResult:
    key = _detect_key(video_id, config)
    if ws.stage_digest("detect") == key:
        return StageResult("detect", True, 0.0, {"candidates": len(_candidates(ws))})
    started = time.perf_counter()
    long_edge = config.activity.long_edge
    frames = _ticking(iter_frames(info, long_edge, config.runtime.ffmpeg_threads, gray=True), info.frame_count, tick)
    activity, cuts = activity_series(frames, config.activity_roi, config.activity)
    candidates = find_candidates(activity, info.fps, config.activity, cuts)
    ws.detection.mkdir(parents=True, exist_ok=True)
    np.save(ws.detection / "activity.npy", activity)
    write_json(ws.detection / "candidates.json", {
        "video_id": video_id,
        "decoded_frames": int(activity.size),
        "probed_frames": info.frame_count,
        "fps": info.fps,
        "scene_cuts": cuts,
        "candidates": [asdict(c) for c in candidates],
    })
    seconds = time.perf_counter() - started
    ws.mark_stage("detect", key, {"seconds": round(seconds, 2)})
    log(f"detect: {activity.size} フレームから候補 {len(candidates)} 件・場面の切り替わり {len(cuts)} か所（{seconds:.1f} 秒）")
    return StageResult("detect", False, seconds, {"candidates": len(candidates)})


def _pose_key(ws: Workspace, config: GameConfig) -> str:
    return digest([ANALYSIS_VERSION, ws.stage_digest("detect"), config.models, config.roles])


def _collect_tracks(info, config, candidates, backend, todo, log) -> Iterator[tuple[int, dict[str, list[PoseSample]]]]:
    """区間ごと・役割ごとに骨格を集め、区間が終わるたびに返す。todo に入っている区間だけ推論する。"""
    windows = sorted((c.start_frame, c.end_frame, i) for i, c in enumerate(candidates) if i in todo)
    tracker, roles = IouTracker(), RoleAssigner(config.roles, info.width, info.height)
    cursor, current = 0, None
    for index, frame in iter_frames(info, None, config.runtime.ffmpeg_threads):
        while cursor < len(windows) and index >= windows[cursor][1]:
            if current is not None:
                yield windows[cursor][2], current
                current = None
            cursor += 1
        if cursor >= len(windows):
            break
        start, end, ci = windows[cursor]
        if index < start:
            continue
        if current is None:
            tracker.reset()
            roles.reset()
            current = {r: [] for r in ROLES}
            log(f"pose: {pitch_id(ci)}（フレーム {start}〜{end - 1}）")
        assigned = roles.assign(tracker.update(index, backend.infer(frame, roles.eligible)))
        t = info.time_of(index)
        for role in ROLES:
            hit = assigned.get(role)
            current[role].append(PoseSample(index, t, hit.track_id if hit else None, hit.person if hit else None))
    if current is not None and cursor < len(windows):
        # 動画の最後で終わる区間
        yield windows[cursor][2], current


def run_pose(info, video_id, config, ws, backend_factory: Callable[[], PoseBackend], log: Log, tick: Tick = no_tick) -> StageResult:
    key = _pose_key(ws, config)
    candidates = _candidates(ws)
    done = {i for i in range(len(candidates))
            if (read_json(ws.pitch_dir(pitch_id(i)) / "pose.done.json") or {}).get("digest") == key}
    todo = set(range(len(candidates))) - done
    if not todo and ws.stage_digest("pose") == key:
        return StageResult("pose", True, 0.0, {"pitches": len(candidates)})
    started = time.perf_counter()
    if todo:
        tick("pose", len(done), len(candidates))
        backend = backend_factory()
        # 区間が終わるたびに書き出す。途中で止まっても、済んだ区間は次の実行で再利用する
        for count, (ci, by_role) in enumerate(_collect_tracks(info, config, candidates, backend, todo, log), len(done) + 1):
            _write_pitch(ws, ci, by_role, info, backend.describe(), key)
            tick("pose", count, len(candidates))
    seconds = time.perf_counter() - started
    ws.mark_stage("pose", key, {"seconds": round(seconds, 2), "processed": len(todo), "reused": len(done)})
    log(f"pose: 推論 {len(todo)} 区間・再利用 {len(done)} 区間（{seconds:.1f} 秒）")
    return StageResult("pose", False, seconds, {"processed": len(todo), "reused": len(done)})


def _write_pitch(ws, ci, by_role, info, backend_info, key) -> None:
    pid = pitch_id(ci)
    directory = ws.pitch_dir(pid)
    for role, samples in by_role.items():
        track = PoseTrack(role, tuple(samples))
        write_json(directory / f"{role}.pose.json", to_pose_json(track, pid, info.fps, info.path, backend_info))
    # 完了印は最後に書く（骨格の書き出し中に止まったら、その区間はやり直す）
    write_json(directory / "pose.done.json", {"digest": key, "backend": backend_info})


def run_verify(info: VideoInfo, video_id: str, config: GameConfig, ws: Workspace, log: Log) -> StageResult:
    """骨格（pose.json）だけを読んで投球かを判定する。推論はしないので、しきい値を変えてもすぐやり直せる。"""
    key = _verify_key(ws, config)
    if ws.stage_digest("verify") == key:
        return StageResult("verify", True, 0.0, {})
    started = time.perf_counter()
    candidates = _candidates(ws)
    for i in range(len(candidates)):
        directory = ws.pitch_dir(pitch_id(i))
        tracks = {r: from_pose_json(read_json(directory / f"{r}.pose.json")) for r in ROLES}
        verdict = verify(tracks["pitcher"], config.verify)
        release = find_release(tracks["pitcher"], home_direction(config.roles))
        write_json(directory / "verdict.json", {
            "video_id": video_id,
            **asdict(verdict),
            "release": asdict(release),
            "batter": asdict(judge_swing(tracks["batter"], release.frame)),
            "observed_rate": {role: round(t.observed_rate, 4) for role, t in tracks.items()},
        })
    _write_events(ws, candidates, info, video_id, config)
    seconds = time.perf_counter() - started
    ws.mark_stage("verify", key, {"seconds": round(seconds, 2)})
    log(f"verify: {len(candidates)} 区間を判定（{seconds:.1f} 秒）")
    return StageResult("verify", False, seconds, {"pitches": len(candidates)})


def _write_events(ws: Workspace, candidates: list[Candidate], info: VideoInfo, video_id: str, config: GameConfig) -> None:
    events = []
    for i, c in enumerate(candidates):
        verdict = read_json(ws.pitch_dir(pitch_id(i)) / "verdict.json") or {}
        release = verdict.get("release") or {}
        events.append({
            "pitch_id": pitch_id(i),
            "start_frame": c.start_frame,
            "end_frame": c.end_frame,
            "start_sec": round(info.time_of(c.start_frame), 3),
            "end_sec": round(info.time_of(c.end_frame - 1), 3),
            "onset_frame": c.onset_frame,
            "is_pitch": verdict.get("is_pitch"),
            "confidence": verdict.get("confidence"),
            "needs_review": verdict.get("needs_review", True),
            "evidence": {
                "activity_peak": round(c.peak_activity, 1),
                "activity_threshold": round(c.threshold, 1),
                "peak_wrist_speed": verdict.get("peak_wrist_speed"),
                "ankle_lift": verdict.get("ankle_lift"),
                "release_frame_candidate": release.get("frame"),
                "release_confidence": release.get("confidence"),
                "release_missing_reason": release.get("reason"),
                "throwing_hand_estimate": release.get("throwing_hand"),
                "batter": verdict.get("batter"),
            },
            "reasons": verdict.get("reasons", []),
        })
    write_json(ws.detection / "pitch-events.json", {"video_id": video_id, "fps": info.fps, "events": events})
    pitches = [e for e in events if e["is_pitch"]]
    write_json(ws.root / "manifest.json", {
        "analysis_version": ANALYSIS_VERSION,
        "video": {"path": info.path, "id": video_id, "fps": info.fps, "frames": info.frame_count},
        "camera_view": config.camera_view,
        "pitches": [{
            "pitch_id": e["pitch_id"],
            "start_frame": e["start_frame"],
            "end_frame": e["end_frame"],
            "pitcher_pose": f"pitches/{e['pitch_id']}/pitcher.pose.json",
            "batter_pose": f"pitches/{e['pitch_id']}/batter.pose.json",
            "release_frame_candidate": e["evidence"]["release_frame_candidate"],
            "needs_review": e["needs_review"],
            # スコアブックとの照合（Phase 7）で埋める
            "scoresheet": None,
        } for e in pitches],
    })


def run_render(info: VideoInfo, config: GameConfig, ws: Workspace, log: Log, only_pitches: bool = False,
               tick: Tick = no_tick) -> StageResult:
    key = _render_key(ws, only_pitches)
    if ws.stage_digest("render") == key:
        return StageResult("render", True, 0.0, {})
    started = time.perf_counter()
    events = read_json(ws.detection / "pitch-events.json")["events"]
    wanted = [e for e in events if e["is_pitch"] or not only_pitches]
    # 途中で止まっても、済んだ区間は次の実行で再利用する
    targets = [e for e in wanted if not _is_rendered(ws.pitch_dir(e["pitch_id"]), key)]
    reused = len(wanted) - len(targets)
    tick("render", reused, len(wanted))
    windows = sorted((e["start_frame"], e["end_frame"], e) for e in targets)
    tracks = {
        e["pitch_id"]: {r: _index(from_pose_json(read_json(ws.pitch_dir(e["pitch_id"]) / f"{r}.pose.json"))) for r in ROLES}
        for e in targets
    }
    cursor, sink, sheet = 0, None, {}

    def finish(event: dict) -> None:
        _finish(sink, sheet, ws, event)
        directory = ws.pitch_dir(event["pitch_id"])
        os.replace(directory / PART, directory / CLIP)
        try:
            (directory / BURNED).unlink(missing_ok=True)
        except PermissionError:
            pass  # アプリで再生中。残っても CLIP を先に使う
        write_json(ws.pitch_dir(event["pitch_id"]) / RENDERED, {"digest": key})
        tick("render", reused + cursor + 1, len(wanted))

    for index, frame in iter_frames(info, None, config.runtime.ffmpeg_threads):
        while cursor < len(windows) and index >= windows[cursor][1]:
            finish(windows[cursor][2])
            sink, sheet, cursor = None, {}, cursor + 1
        if cursor >= len(windows):
            break
        start, _end, event = windows[cursor]
        if index < start:
            continue
        if sink is None:
            sink = VideoSink(ws.pitch_dir(event["pitch_id"]) / PART, info.width, info.height, info.fps,
                             config.runtime.ffmpeg_threads)
        sink.write(frame)
        if index in _sheet_frames(event):
            sheet[index] = _overlay(frame, index, info, event, tracks[event["pitch_id"]])
    if sink:
        finish(windows[cursor][2])
    seconds = time.perf_counter() - started
    ws.mark_stage("render", key, {"seconds": round(seconds, 2), "videos": len(wanted), "reused": reused})
    log(f"render: {len(targets)} 本・再利用 {reused} 本（{seconds:.1f} 秒）")
    return StageResult("render", False, seconds, {"videos": len(wanted), "reused": reused})


RENDERED, PART = "render.done.json", "clip.part.mp4"
"""書き終わるまでは別の名前にし、途中で止まっても、前の動画を見られるままにする"""


def _is_rendered(directory: Path, key: str) -> bool:
    return (read_json(directory / RENDERED) or {}).get("digest") == key and (directory / CLIP).is_file()


def _sheet_frames(event: dict) -> tuple[int, int, int]:
    """確認用の3コマ: 動き出し・リリース候補（無ければ区間の中ほど）・区間の終わり近く。"""
    release = event["evidence"]["release_frame_candidate"]
    middle = (event["start_frame"] + event["end_frame"]) // 2
    return (event["onset_frame"], release if release is not None else middle, event["end_frame"] - 2)


def _finish(sink: VideoSink | None, sheet: dict[int, np.ndarray], ws: Workspace, event: dict) -> None:
    """区間の終わりで動画を閉じ、3コマを横に並べた sheet.jpg を書く。人が投球かを見分けるための画像。"""
    if sink is not None:
        sink.close()
    if not sheet:
        return
    tiles = []
    for _, image in sorted(sheet.items()):
        height, width = image.shape[:2]
        tiles.append(cv2.resize(image, (640, round(height * 640 / width))))
    write_jpeg(ws.pitch_dir(event["pitch_id"]) / "sheet.jpg", np.hstack(tiles), 80)


def _index(track: PoseTrack) -> dict[int, PoseSample]:
    return {s.frame_index: s for s in track.samples}


def _overlay(frame, index, info, event, tracks) -> np.ndarray:
    image = frame.copy()
    for role, samples in tracks.items():
        s = samples.get(index)
        if s is not None and s.person is not None:
            draw_person(image, s.person, ROLE_COLORS.get(role, OTHER_COLOR), f"{role} #{s.track_id}")
    marker = " <release?>" if index == event["evidence"]["release_frame_candidate"] else ""
    review = " needs review" if event["needs_review"] else ""
    draw_header(image, [
        f"{event['pitch_id']}  frame {index}  t={info.time_of(index):.3f}s{marker}",
        f"pitch={event['is_pitch']} conf={event['confidence']}{review}",
    ])
    return image
