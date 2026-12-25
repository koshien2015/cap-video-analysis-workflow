"""1球ごとに、コース・ゾーン・姿勢の数値を測る。course-report と、全試合の SQLite の両方が使う。"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import cv2

from .camera import Camera, solve_camera
from .clips import clip_path
from .config import ConfigError, MarksConfig
from .course import (READ_POINTS, SWEEP_FRACTION, Point, batter_side, in_zone, measure_delivery, position_at,
                     strike_zone)
from .evaluate import TruthError
from .inputs import all_points, load_inputs
from .form import measure_form
from .keyframes import home_direction
from .labels import OUTCOME_LABELS
from .pitches import Pitch, game_config, iter_pitches
from .posetrack import PoseTrack, from_pose_json
from .workspace import Workspace, read_json

PRACTICE = OUTCOME_LABELS["no_batter"]
NO_BATTER = "打者なし"
CHECK_SHIFTS, CHECK_FRACTIONS = (-2, 2), (0.5, 0.7, 0.9)
"""ベースに届く時刻（コマ）と、姿勢を測る瞬間をずらしても、関係が変わらないかを見る"""


@dataclass(frozen=True)
class Setup:
    """1試合で共通のもの。"""

    ws: Workspace
    marks: MarksConfig
    size: tuple[int, int]
    camera: Camera
    direction: int
    people: dict[str, str]
    points: dict[str, dict[int, Point]]
    bounces: dict[str, int]


def marks_of(ws: Workspace) -> MarksConfig:
    marks = game_config(ws).marks
    if marks is None:
        raise ConfigError("config.json に marks（投手板とホームベースの位置）が要ります。書き方は docs/analysis.md にあります")
    return marks


def frame_size(ws: Workspace) -> tuple[int, int]:
    index = read_json(ws.reports / "cap-sheets" / "index.json")
    if index is not None:
        return index["width"], index["height"]
    for directory in sorted(ws.pitches.glob("*")):
        video = cv2.VideoCapture(str(clip_path(directory)))
        size = int(video.get(cv2.CAP_PROP_FRAME_WIDTH)), int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))
        video.release()
        if min(size) > 0:  # 開けない動画は、OpenCV の版によって 0 か -1 になる
            return size
    raise TruthError("動画の大きさが分かりません。先に cap-sheet を実行してください")


def load_setup(ws: Workspace) -> Setup:
    """キャップの位置をまだ読んでいなければ、points は空になる。"""
    return setup_of(ws, marks_of(ws), frame_size(ws))


def setup_of(ws: Workspace, marks: MarksConfig, size: tuple[int, int], camera: Camera | None = None) -> Setup:
    """camera は、もう求めてあれば渡す。"""
    config = game_config(ws)
    return Setup(ws, marks, size, camera or solve_camera(marks, size), home_direction(config.roles), {s.name: s.person for s in config.pitchers},
                 all_points(ws), load_inputs(ws).bounces)


def measure_row(setup: Setup, p: Pitch) -> dict:
    """リリースが分かる球を測る。キャップの位置が無くても、コース以外は出す。"""
    marks, camera, release, hand = setup.marks, setup.camera, p.release.frame, p.release.throwing_hand
    points, bounce = setup.points.get(p.pitch_id, {}), setup.bounces.get(p.pitch_id)
    pose, game = read_json(setup.ws.pitch_dir(p.pitch_id) / "batter.pose.json"), setup.ws.root.name
    batter = from_pose_json(pose) if pose else PoseTrack("batter", ())
    arrival = release + round(marks.arrival_sec * p.fps)
    found = {s: None if bounce is not None and arrival + s >= bounce else position_at(points, arrival + s) for s in (0, *CHECK_SHIFTS)}
    courses = {s: None if at is None else tuple(round(float(v), 4) for v in camera.at_depth((at.x, at.y), 0)[[0, 2]])
               for s, at in found.items()}
    zone = strike_zone(batter, release, camera)

    heads = {f: measure_form(p.track, f, hand).head_range_x for f in (release - 1, release, release + 1)}

    def delivery(frame: int, fraction: float) -> dict:
        return asdict(measure_delivery(p.track, frame, hand, p.fps, camera, marks.distance_m, setup.direction, heads[frame], fraction))

    return {"game": game, "person": setup.people.get(p.pitcher) or f"{game}_{p.pitcher}",
            "bounced": bounce is not None and arrival >= bounce,
            "pitch_id": p.pitch_id, "pitcher": p.pitcher, "pitch_type": p.pitch_type or "球種未入力", "outcome": p.outcome,
            "group": p.group, "side": batter_side(batter, marks, setup.size[0]) or NO_BATTER, "courses": courses,
            "extended": bool(found[0] and found[0].extended), "zone": zone,
            "in_zone": None if courses[0] is None or zone is None else in_zone(courses[0], zone),
            "values": {f: delivery(release, f) for f in (SWEEP_FRACTION, *CHECK_FRACTIONS)},
            "moved": [delivery(release + d, SWEEP_FRACTION) for d in (-1, 1)]}


def build_rows(ws: Workspace) -> list[dict]:
    """キャップの位置を読んだ球だけを返す。"""
    marks_of(ws)
    if read_json(ws.reports / "cap-sheets" / "index.json") is None:
        raise TruthError("先に cap-sheet を実行してください")
    if not all_points(ws):
        raise TruthError(f"キャップの位置がありません: {ws.reports / READ_POINTS}")
    setup = load_setup(ws)
    rows = [measure_row(setup, p) for p in iter_pitches(ws)
            if p.pitch_id in setup.points and p.release.frame is not None and p.outcome != PRACTICE]
    if not rows:
        raise TruthError("集計できる球がありません")
    return rows
