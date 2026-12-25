"""保存済みの骨格、試合設定、手入力のラベルを投球単位で読み出す。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from .config import GameConfig, PitcherSpan, load_config, parse_config
from .evaluate import TruthError, read_events
from .inputs import Result, load_inputs, true_pitch_ids
from .keyframes import Release, find_release, fixed_release, home_direction
from .labels import GROUPS, OUTCOME_LABELS, PITCH_TYPES
from .posetrack import PoseTrack, from_pose_json
from .workspace import Workspace, read_json

def game_config(ws: Workspace) -> GameConfig:
    """人が直した config.json を優先し、無ければ解析で使った設定を読む。"""
    path = ws.root / "config.json"
    if path.is_file():
        return load_config(path)
    return parse_config({k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"})


def read_fixes(ws: Workspace, events: list[dict]) -> dict[str, int]:
    """人が直したリリースのコマ。書いていない球は自動の候補を使う。"""
    fixes = load_inputs(ws).release_fixes
    ranges = {e["pitch_id"]: (e["start_frame"], e["end_frame"]) for e in events}
    for pid, frame in fixes.items():
        if pid not in ranges:
            raise TruthError(f"候補に無い区間のリリースを直しています: {pid}")
        first, end = ranges[pid]
        if not first <= frame < end:
            raise TruthError(f"{pid} のリリース {frame} が区間 {first}〜{end - 1} の外にあります")
    return fixes


def release_of(track: PoseTrack, direction: int | None, fix: int | None) -> Release:
    return find_release(track, direction) if fix is None else fixed_release(track, direction, fix)


def pitcher_of(pid: str, spans: tuple[PitcherSpan, ...]) -> str:
    names = [s.name for s in spans if s.from_pitch <= pid]
    return names[-1] if names else "投手"


@dataclass(frozen=True)
class Pitch:
    pitch_id: str
    pitcher: str
    start_sec: float
    start_frame: int
    fps: float
    track: PoseTrack
    release: Release
    pitch_type: str
    outcome: str
    group: str
    memo: str
    speed_kmh: float | None = None


def iter_pitches(ws: Workspace) -> Iterator[Pitch]:
    config, own = game_config(ws), load_inputs(ws)
    results = own.results
    direction = home_direction(config.roles)
    data = read_events(ws)
    events = data["events"]
    selected, fixes = set(true_pitch_ids(ws, events)), read_fixes(ws, events)
    for event in events:
        pid = event["pitch_id"]
        if pid not in selected:
            continue
        pose = read_json(ws.pitch_dir(pid) / "pitcher.pose.json")
        track = from_pose_json(pose)
        result = results.get(pid, Result("", None, ""))
        yield Pitch(
            pitch_id=pid, pitcher=pitcher_of(pid, config.pitchers),
            start_sec=event["start_sec"], start_frame=event["start_frame"],
            fps=pose["meta"].get("fps", data["fps"]),
            track=track, release=release_of(track, direction, fixes.get(pid)),
            pitch_type="" if result.pitch_type is None else PITCH_TYPES[result.pitch_type], outcome=OUTCOME_LABELS.get(result.outcome, ""),
            group=GROUPS.get(result.outcome, "strike"), memo=result.memo, speed_kmh=own.speeds.get(pid),
        )
