"""保存済みの骨格、試合設定、手入力のラベルを投球単位で読み出す。"""

from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass

from .config import GameConfig, PitcherSpan, load_config, parse_config
from .evaluate import TruthError, read_events, read_release_frames, true_pitch_ids
from .keyframes import Release, find_release, fixed_release, home_direction
from .posetrack import PoseTrack, from_pose_json
from .workspace import Workspace, read_json

# (CSV に書く値, 表示, 振ったか)
OUTCOMES = (
    ("called_strike", "見送りストライク", False),
    ("ball", "ボール", False),
    ("swinging_strike", "空振り", True),
    ("foul", "ファウル", True),
    ("in_play_out", "打球（アウト）", True),
    ("in_play_hit", "打球（安打）", True),
    ("hit_by_pitch", "死球", False),
    ("no_batter", "打者なし", None),
    ("unknown", "分からない", None),
)
# 番号は scoresheet の lib/constants/breakingBall.ts と同じ
PITCH_TYPES = ("ストレート", "カーブ", "スライダー", "シンカー", "シュート", "フォーク", "チェンジアップ", "不明", "ライズ",
               "カットボール", "縦スライダー", "ナックル", "ツーシーム")

OUTCOME_LABELS = {key: label for key, label, _ in OUTCOMES}
GROUPS = {"ball": "ball", "hit_by_pitch": "ball", "no_batter": "other", "unknown": "other", "": "other"}
"""図の色分け。ここに無い結果（見送り・空振り・ファウル・打球）はストライク"""


def game_config(ws: Workspace) -> GameConfig:
    """人が直した config.json を優先し、無ければ解析で使った設定を読む。"""
    path = ws.root / "config.json"
    if path.is_file():
        return load_config(path)
    return parse_config({k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"})


def _labels(ws: Workspace) -> dict[str, dict[str, str]]:
    path = ws.reports / "pitch-results.csv"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: r for r in csv.DictReader(f)}
    for pid, row in rows.items():
        kind = row.get("pitch_type") or ""
        if row["outcome"] and row["outcome"] not in OUTCOME_LABELS:
            raise TruthError(f"{pid} の結果が分かりません: {row['outcome']}")
        if kind and not (kind.isdigit() and int(kind) < len(PITCH_TYPES)):
            raise TruthError(f"{pid} の球種が分かりません: {kind}")
    return rows


def read_fixes(ws: Workspace, events: list[dict]) -> dict[str, int]:
    """人が直したリリースのコマ。書いていない球は自動の候補を使う。"""
    path = ws.reports / "release-fixes.csv"
    fixes = read_release_frames(path) if path.is_file() else {}
    ranges = {e["pitch_id"]: (e["start_frame"], e["end_frame"]) for e in events}
    for pid, frame in fixes.items():
        if pid not in ranges:
            raise TruthError(f"候補に無い区間のリリースを直しています: {pid}")
        first, end = ranges[pid]
        if not first <= frame < end:
            raise TruthError(f"{pid} のリリース {frame} が区間 {first}〜{end - 1} の外にあります: {path}")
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


def iter_pitches(ws: Workspace) -> Iterator[Pitch]:
    config, labels = game_config(ws), _labels(ws)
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
        label = labels.get(pid, {})
        kind, outcome = label.get("pitch_type") or "", label.get("outcome") or ""
        yield Pitch(
            pitch_id=pid, pitcher=pitcher_of(pid, config.pitchers),
            start_sec=event["start_sec"], start_frame=event["start_frame"],
            fps=pose["meta"].get("fps", data["fps"]),
            track=track, release=release_of(track, direction, fixes.get(pid)),
            pitch_type=PITCH_TYPES[int(kind)] if kind else "", outcome=OUTCOME_LABELS.get(outcome, ""),
            group=GROUPS.get(outcome, "strike"), memo=label.get("memo") or "",
        )
