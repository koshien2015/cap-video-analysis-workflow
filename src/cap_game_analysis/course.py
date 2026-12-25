"""ホームベース付近でのキャップの位置（コース）を求め、フォームの数値との関係を調べる。

軌道は人か画像を読めるモデルが読み取り、reports/cap-points.csv に置く。読み方はこのモジュールの対象外。
コースは、投手板とホームベースから求めたカメラの位置を使い、ベースの前の辺の上の面での位置（m）に直す。
"""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist
from typing import Mapping

import numpy as np

from .camera import PLATE_M, Camera
from .config import MarksConfig
from .evaluate import TruthError
from .insights import LEVEL
from .posetrack import PoseTrack, joint, torso_length

COURSE_VERSION = "course/0.3"
MAX_GAP_FRAMES = 4
"""読んだコマの間がこれより空いていれば補わない"""
MAX_EXTEND_FRAMES = 2
"""打たれたり捕られたりして最後が見えない球は、このコマ数まで直線で延ばす"""
CAP_MARGIN_M = 0.04
"""ゾーンの端にキャップがかかる分の余裕"""
MIN_PITCHES = 8
SHUFFLES = 4000
MIN_SCORE = 0.3
FIELDS = ("pitch_id", "frame_index", "x", "y")
READ_POINTS, AUTO_POINTS = "cap-points.csv", "cap-auto.csv"
"""読み取った位置と、track-cap がモデルで求めた位置"""
BOUNCED = "bounced"
"""任意の列。床に着いた後のコマに 1 を書く"""

Point = tuple[float, float]


@dataclass(frozen=True)
class CapPosition:
    x: float
    y: float
    extended: bool
    """読んだ範囲の外へ延ばした値か"""


@dataclass(frozen=True)
class Zone:
    """床からの高さ（m）。"""

    bottom: float
    top: float


@dataclass(frozen=True)
class Relation:
    axis: str
    metric: str
    r: float
    """順位相関（-1〜1）"""
    p_alone: float
    """この組だけを見たときの、偶然でも出る確率"""
    p: float
    """全部の数値と両方の軸を見たことを織り込んだ、偶然でも出る確率"""


def read_points(path: Path) -> dict[str, dict[int, Point]]:
    """投球 → 元の動画のフレーム番号 → 画面上の位置（px）。"""
    if not path.is_file():
        raise TruthError(f"キャップの位置がありません: {path}")
    result: dict[str, dict[int, Point]] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not set(FIELDS) <= set(reader.fieldnames or ()):
            raise TruthError(f"{path.name} の列は {', '.join(FIELDS)} にしてください")
        for line, row in enumerate(reader, 2):
            try:
                frame, x, y = int(row["frame_index"]), float(row["x"]), float(row["y"])
            except (TypeError, ValueError) as exc:
                raise TruthError(f"{path.name} の{line}行目の数が読めません") from exc
            points = result.setdefault(row["pitch_id"], {})
            if not re.fullmatch(r"pitch-\d{4}", row["pitch_id"]) or not (math.isfinite(x) and math.isfinite(y)) or frame in points:
                raise TruthError(f"{path.name} の{line}行目が正しくないか、同じコマが2回あります")
            points[frame] = (x, y)
    return result


def read_all_points(reports: Path) -> dict[str, dict[int, Point]]:
    """人か AI が読んだ球はその位置を、読んでいない球は track-cap がモデルで求めた位置を使う。球の中では混ぜない。"""
    return {k: v for name in (AUTO_POINTS, READ_POINTS) if (reports / name).is_file() for k, v in read_points(reports / name).items()}


def read_bounces(path: Path) -> dict[str, int]:
    """投球 → 床に着いた後の最初のコマ。床に着く前の球だけがコースを表すので、ここから先の位置は使わない。"""
    result: dict[str, int] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for line, row in enumerate(csv.DictReader(f), 2):
            mark = (row.get(BOUNCED) or "").strip()
            if mark not in ("", "0", "1"):
                raise TruthError(f"{path.name} の{line}行目の {BOUNCED} は、1 か空欄にしてください")
            if mark == "1":
                frame = int(row["frame_index"])
                result[row["pitch_id"]] = min(frame, result.get(row["pitch_id"], frame))
    return result


def position_at(points: Mapping[int, Point], frame: int) -> CapPosition | None:
    frames = sorted(points)
    if len(frames) < 2 or frame < frames[0] or frame > frames[-1] + MAX_EXTEND_FRAMES:
        return None
    after = min(max(1, sum(f < frame for f in frames)), len(frames) - 1)
    a, b = frames[after - 1], frames[after]
    if b - a > MAX_GAP_FRAMES and frame not in (a, b):
        return None
    t = (frame - a) / (b - a)
    x, y = (points[a][i] + t * (points[b][i] - points[a][i]) for i in (0, 1))
    return CapPosition(x, y, frame > frames[-1])


@dataclass(frozen=True)
class Delivery:
    """1球の姿勢の数値。取れない数値は None。"""

    foot_x: float | None = None
    hip_x: float | None = None
    lean: float | None = None
    shoulder_tilt: float | None = None
    arm_height: float | None = None
    head_travel: float | None = None


# (名前, 表示, 説明)
METRICS = (
    ("foot_x", "軸足の位置", "投手板の中央からの左右（m）。右がプラス。リリースの1秒前から0.4秒前までの中央値"),
    ("hip_x", "腰の位置", "投手板とベースを結ぶ線からの左右（m）。右がプラス。前後の動きも少し混ざる"),
    ("lean", "体の傾き", "腰に対する肩の左右の傾き（度）。右がプラス"),
    ("shoulder_tilt", "肩の傾き", "投げる側の肩が、反対の肩よりどれだけ高いか（胴長比）。低ければマイナス"),
    ("arm_height", "腕の高さ", "腰から投げる手首までの高さ（胴長比）"),
    ("head_travel", "頭の移動", "リリース前の1秒で、画面の横方向に頭が動いた幅（胴長比）。体が前へ進む動きを含む"),
)
SWEEP_FRACTION = 0.8
"""投げる手が後ろから前へ出る動きの、この割合まで進んだ瞬間の姿勢を測る（30fps でリリースの約0.05秒前）。
コマの間は補う。リリースのコマを基準にするので、リリースが1コマずれればこの瞬間もずれる"""
SWEEP_SEC = 0.234
HIP_FORWARD_M = 1.0
"""リリース時の腰は、投手板よりこれだけ前にあるとみなす"""
ANKLE_M = 0.08


def _snapshot(person, hand: str, scale: float, camera: Camera, depth: float) -> dict[str, float] | None:
    other = "left" if hand == "right" else "right"
    names = (f"{hand}_wrist", f"{hand}_shoulder", f"{other}_shoulder", "left_hip", "right_hip")
    wrist, near, far, *hips = (joint(person, n, MIN_SCORE) for n in names)
    if any(p is None for p in (wrist, near, far, *hips)):
        return None
    hip, shoulder = (hips[0] + hips[1]) / 2, (near + far) / 2
    return {"reach": float(wrist[0] - hip[0]), "hip_x": float(camera.at_depth(hip, depth)[0]),
            "lean": math.degrees(math.atan2(shoulder[0] - hip[0], hip[1] - shoulder[1])),
            "shoulder_tilt": float(far[1] - near[1]) / scale, "arm_height": float(hip[1] - wrist[1]) / scale}


def _at_sweep(frames: Mapping[int, dict[str, float]], direction: int, fraction: float) -> dict[str, float] | None:
    """投げる手が fraction まで前へ出た瞬間の値。前後のコマから直線で補う。"""
    if len(frames) < 3:
        return None
    reach = {k: direction * v["reach"] for k, v in frames.items()}
    last = max(frames)
    back = min(frames, key=lambda k: reach[k])
    level = reach[back] + fraction * (reach[last] - reach[back])
    order = [k for k in sorted(frames) if k >= back]
    for a, b in zip(order, order[1:]):
        if b - a <= 2 and reach[a] < level <= reach[b]:
            t = (level - reach[a]) / (reach[b] - reach[a])
            return {k: frames[a][k] + t * (frames[b][k] - frames[a][k]) for k in frames[a]}
    return None


def measure_delivery(track: PoseTrack, release: int, hand: str, fps: float, camera: Camera, distance_m: float,
                     direction: int, head_travel: float | None, fraction: float = SWEEP_FRACTION) -> Delivery:
    people = {s.frame_index: s.person for s in track.samples}
    second = round(fps)
    scale = torso_length([s for s in track.samples if release - second <= s.frame_index <= release], 0.5)
    if not scale:
        return Delivery(head_travel=head_travel)
    ankles = [a for k in range(release - second, release - round(0.4 * fps) + 1)
              if (a := joint(people.get(k), f"{hand}_ankle", MIN_SCORE)) is not None]
    foot = float(np.median([camera.at_height(a, ANKLE_M)[0] for a in ankles])) if ankles else None
    frames = {k: v for k in range(release - round(SWEEP_SEC * fps), release + 1)
              if (v := _snapshot(people.get(k), hand, scale, camera, HIP_FORWARD_M - distance_m)) is not None}
    own = _at_sweep(frames, direction, fraction) or {}
    return Delivery(foot_x=foot, head_travel=head_travel, **{k: v for k, v in own.items() if k != "reach"})


def strike_zone(batter: PoseTrack, release: int, camera: Camera) -> Zone | None:
    """リリースまでの構えから、肩と腰の中間から膝までをゾーンとする。目安であり、審判の判定ではない。"""
    tops, bottoms = [], []
    for s in batter.samples:
        if s.frame_index > release:
            continue
        found = {part: [camera.at_depth(p, 0)[2] for side in ("left", "right")
                        if (p := joint(s.person, f"{side}_{part}", MIN_SCORE)) is not None] for part in ("shoulder", "hip", "knee")}
        if all(found.values()):
            tops.append((np.mean(found["shoulder"]) + np.mean(found["hip"])) / 2)
            bottoms.append(np.mean(found["knee"]))
    return Zone(float(np.median(bottoms)), float(np.median(tops))) if tops else None


def batter_side(batter: PoseTrack, marks: MarksConfig, width: int) -> str | None:
    """投手の後ろから見て、ベースの右に立てば右打者。打者がいなければ None。"""
    boxes = [s.person.box for s in batter.samples if s.person is not None]
    if not boxes:
        return None
    x1, _, x2, _ = np.median(np.array(boxes), axis=0)
    return "右打者" if (x1 + x2) / 2 > (marks.plate[0][0] + marks.plate[1][0]) / 2 * width else "左打者"


def in_zone(course: Point, zone: Zone) -> bool:
    return abs(course[0]) <= PLATE_M / 2 + CAP_MARGIN_M and zone.bottom - CAP_MARGIN_M <= course[1] <= zone.top + CAP_MARGIN_M


def _ranks(values: np.ndarray, strata: np.ndarray) -> np.ndarray:
    """組ごとの順位を、0 を中心に -0.5〜0.5 へそろえる。1つしか無い組は比べる相手がいないので除く。"""
    out = np.full(len(values), np.nan)
    for s in np.unique(strata):
        at = np.flatnonzero((strata == s) & ~np.isnan(values))
        if len(at) < 2:
            continue
        _, inverse, counts = np.unique(values[at], return_inverse=True, return_counts=True)
        out[at] = ((np.cumsum(counts) - (counts - 1) / 2)[inverse] - (len(at) + 1) / 2) / len(at)
    return out


def _correlate(a: np.ndarray, b: np.ndarray) -> float:
    ok = ~np.isnan(a) & ~np.isnan(b)
    size = math.sqrt(float((a[ok] ** 2).sum() * (b[ok] ** 2).sum()))
    return 0.0 if size == 0 else float((a[ok] * b[ok]).sum()) / size


def correlation(metric: np.ndarray, course: np.ndarray, strata: np.ndarray | None = None) -> float:
    """順位相関。strata を渡すと、その組の中だけで比べる。"""
    strata = np.zeros(len(metric)) if strata is None else strata
    ok = ~np.isnan(metric) & ~np.isnan(course)
    return _correlate(_ranks(metric[ok], strata[ok]), _ranks(course[ok], strata[ok]))


def relate(metrics: Mapping[str, np.ndarray], course: Mapping[str, np.ndarray], strata: np.ndarray | None = None,
           seed: int = 0) -> list[Relation]:
    """1つの球種の中での関係。球が足りなければ空。strata（試合）を渡すと、その中だけで比べ、試合の間の差は見ない。"""
    count = len(next(iter(course.values())))
    strata = np.zeros(count) if strata is None else strata
    members = [np.flatnonzero(strata == s) for s in np.unique(strata)]
    a, b = ({k: _ranks(v, strata) for k, v in group.items()} for group in (metrics, course))
    pairs = [(axis, name) for axis in b for name in a if (~np.isnan(a[name]) & ~np.isnan(b[axis])).sum() >= MIN_PITCHES]
    if not pairs:
        return []
    rng = np.random.default_rng(seed)
    # 縦と横を一緒に並べ替え、コースの縦横の関係を保つ。並べ替えは同じ試合の中だけで行う
    shuffled = []
    for _ in range(SHUFFLES):
        order = np.arange(count)
        for at in members:
            order[at] = rng.permutation(at)
        shuffled.append([abs(_correlate(a[name], b[axis][order])) for axis, name in pairs])
    chance = np.array(shuffled)
    largest, result = chance.max(axis=1), []
    for i, (axis, name) in enumerate(pairs):
        r = _correlate(a[name], b[axis])
        alone, among = (float((1 + (v >= abs(r) - 1e-9).sum()) / (SHUFFLES + 1)) for v in (chance[:, i], largest))
        result.append(Relation(axis, name, round(r, 3), alone, among))
    return sorted(result, key=lambda x: (x.p, -abs(x.r)))


def needed_pitches(r: float, tests: int, power: float = 0.8) -> int:
    """強さ r の相関を、tests 個の数値を同時に見ても power の確率で見つけられる球数（近似）。"""
    z = NormalDist().inv_cdf(1 - LEVEL / tests / 2) + NormalDist().inv_cdf(power)
    return math.ceil((z / math.atanh(r)) ** 2 + 3)
