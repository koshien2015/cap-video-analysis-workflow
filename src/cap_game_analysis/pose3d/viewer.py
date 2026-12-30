"""推定した3Dの骨格を、もとの映像と2D骨格に合わせて見るページを作る。

ページは作業フォルダの reports/ に置き、ブラウザで直接開く。1球の中身は、選んだときに読む別のファイルに分ける。
"""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
from typing import Any

from ..backends import KEYPOINT_NAMES
from ..keyframes import find_release, fixed_release, home_direction
from ..pitches import game_config
from ..posetrack import PoseTrack, from_pose_json, joint
from ..render import EDGES
from ..workspace import Workspace, read_json, write_json
from .lifting import INTERPOLATED, MIN_SCORE, MISSING, PREPARE_VERSION, LiftError, prepare
from .run import SCHEMA_VERSION
from .skeleton import H36M_NAMES
from .targets import read_labels, read_targets

BONES = (
    ("pelvis", "spine"), ("spine", "neck"), ("neck", "nose"), ("nose", "head"),
    *((a.format(s), b.format(s)) for s in ("left", "right") for a, b in (
        ("neck", "{}_shoulder"), ("{}_shoulder", "{}_elbow"), ("{}_elbow", "{}_wrist"),
        ("pelvis", "{}_hip"), ("{}_hip", "{}_knee"), ("{}_knee", "{}_ankle"))),
)
_CODE = {INTERPOLATED: "1", MISSING: "2"}
OK, STALE, FAILED, NONE = "ok", "stale", "failed", "none"


def run_name(backend: str, stretch: int) -> str:
    return f"{backend} x{stretch}"


def record_failure(ws: Workspace, pitch_id: str, backend: str, stretch: int, message: str) -> None:
    """推定できなかった理由を残し、未解析と区別できるようにする。骨格の無い球には何も作らない。"""
    if (ws.pitch_dir(pitch_id) / "pitcher.pose.json").is_file():
        write_json(ws.pitch_dir(pitch_id) / "pose3d" / backend / f"failed-x{stretch}.json",
                   {"backend": backend, "stretch": stretch, "message": message})


def _run(document: dict[str, Any], source: str) -> dict[str, Any]:
    frames = document["frames"]
    if document["schema_version"] != SCHEMA_VERSION or tuple(document["joint_names"]) != H36M_NAMES:
        raise ValueError("保存の形式が違います")
    if any(len(f["joints"]) != len(H36M_NAMES) or len(f["input_state"]) != len(H36M_NAMES) for f in frames):
        raise ValueError("関節の数が違います")
    current = document["source"]["sha256"] == source and document["preprocess"]["version"] == PREPARE_VERSION
    crop = document["preprocess"]["crop_px"]
    return {
        "status": OK if current else STALE,
        "message": "" if current else "もとの2D骨格か前処理が変わった後、推定し直していません",
        "first": frames[0]["source_frame"], "fpsInference": document["fps_inference"], "crop": [crop["x"], crop["y"], crop["side"]],
        "roots": [f["root"] and [round(v, 4) for v in f["root"]] for f in frames],
        "joints": [[p and [round(v, 4) for v in p] for p in f["joints"]] for f in frames],
        "state": ["".join(_CODE.get(s, "0") for s in f["input_state"]) for f in frames],
    }


def _runs(folder: Path, source: str) -> dict[str, dict]:
    """モデルと倍率ごとに1つ。今の骨格から作った結果、新しい結果の順に選ぶ。"""
    found: dict[str, tuple[tuple, dict]] = {}
    for path in folder.glob("pose3d/*/*/pose3d.json"):
        stretch = 1  # 読めないファイルでは倍率が分からない
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            if "inference" not in document:
                continue  # 倍率を記録する前の結果
            stretch = document["inference"]["stretch"]
            run = _run(document, source)
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            run = {"status": FAILED, "message": f"保存した結果を読めません: {exc}"}
        name = run_name(path.parent.parent.name, stretch)
        rank = (-(OK, STALE, FAILED).index(run["status"]), path.stat().st_mtime_ns)
        if name not in found or rank > found[name][0]:
            found[name] = (rank, run)
    for path in folder.glob("pose3d/*/failed-x*.json"):
        failure = read_json(path)
        name = run_name(failure["backend"], failure["stretch"])
        if name not in found or found[name][1]["status"] != OK:
            found[name] = ((), {"status": FAILED, "message": failure["message"]})
    return {name: run for name, (_, run) in found.items()}


def _pose2d(track: PoseTrack) -> list[list | None]:
    frames: list[list | None] = []
    for s in track.samples:
        points = [joint(s.person, n, MIN_SCORE) for n in KEYPOINT_NAMES]
        frames.append(None if s.person is None else [None if p is None else [round(float(v), 1) for v in p] for p in points])
    return frames


def _extent(track: PoseTrack, fps: float) -> float | None:
    """人物を囲む正方形の一辺。正規化の仕方が違うモデルを、同じ大きさで描くのに使う。"""
    try:
        return prepare(track, fps).crop[2]
    except LiftError:
        return None


def _script(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def write_view(ws: Workspace) -> Path:
    direction, labels = home_direction(game_config(ws).roles), read_labels(ws)
    folder, rows, names = ws.reports / "pose3d-view", [], set()
    folder.mkdir(parents=True, exist_ok=True)
    for pid, fix in read_targets(ws).items():
        pose_file = ws.pitch_dir(pid) / "pitcher.pose.json"
        if not pose_file.is_file():
            continue
        raw = pose_file.read_bytes()
        pose = json.loads(raw)
        track = from_pose_json(pose)
        release = find_release(track, direction) if fix is None else fixed_release(track, direction, fix)
        runs = _runs(ws.pitch_dir(pid), hashlib.sha256(raw).hexdigest())
        names |= runs.keys()
        rows.append({"id": pid, "label": labels.get(pid, ""), "runs": {n: r["status"] for n, r in runs.items()}})
        data = {
            "id": pid, "video": f"../pitches/{pid}/clip.mp4", "fps": pose["meta"]["fps"],
            "first": track.samples[0].frame_index, "count": len(track.samples),
            "release": release.frame, "releaseBy": "自動" if fix is None else "人が修正", "hand": release.throwing_hand,
            "extent": _extent(track, pose["meta"]["fps"]), "pose2d": _pose2d(track), "runs": runs,
        }
        (folder / f"{pid}.js").write_text(f"POSE3D[{json.dumps(pid)}]={_script(data)};\n", encoding="utf-8", newline="\n")
    order = sorted(names, key=lambda n: (n.rsplit(" x", 1)[0], int(n.rsplit(" x", 1)[1])))
    for row in rows:
        row["runs"] = {n: row["runs"].get(n, NONE) for n in order}
    payload = {"game": ws.root.name, "runs": order, "pitches": rows, "joints": H36M_NAMES, "bones": BONES,
               "joints2d": KEYPOINT_NAMES, "bones2d": EDGES}
    here = Path(__file__)
    page = here.with_name("view.html").read_text(encoding="utf-8")
    math = here.with_name("view_math.js").read_text(encoding="utf-8").replace("export const View3D", "const View3D", 1)
    page = page.replace("__TITLE__", html.escape(ws.root.name)).replace("/*__MATH__*/", math).replace("__DATA__", _script(payload))
    path = ws.reports / "pose3d-view.html"
    path.write_text(page, encoding="utf-8", newline="\n")
    return path
