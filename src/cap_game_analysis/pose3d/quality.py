"""正解の3Dが無いときに、リリース付近の推定の信頼性を測る。3Dの誤差ではない。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from ..posetrack import PoseTrack, joint
from .lifting import MIN_SCORE, prepare
from .skeleton import H36M_NAMES

QUALITY_VERSION = "quality/0.2"
BEFORE_SEC, AFTER_SEC = 0.17, 0.07
"""リリース付近とみなす範囲"""
CALM_SEC = 0.6
"""リリースよりこれ以上前を、静かな場面とみなす"""

FEATURES = {
    "elbow_deg": "投げる腕の肘の角度",
    "foot_lead": "踏み出した足が、軸足より奥（打者の方向）に出る量（胴長に対する比）",
    "shoulder_yaw_deg": "肩の線の向き（画面の右が0度、奥が90度）",
    "hip_yaw_deg": "腰の線の向き（画面の右が0度、奥が90度）",
    "trunk_forward_deg": "体の前傾（奥へ倒れるとプラス。カメラの傾きは直していない）",
}
"""リリースのコマで測る3Dの指標。球ごとの比較に使えるかを調べる"""
METRICS = {
    "wrist_gap_pct": "投げる手首と2Dの差の中央値（人物を囲む正方形の一辺に対する%）",
    "arm_ratio": "投げる腕の長さ（球の全体の中央値に対する比）",
    "calm_depth_jitter": "静かな場面での、奥行きのコマごとの揺れ（胴長に対する比）",
    **FEATURES,
    "elbow_2d_deg": "2Dの骨格で測った肘の角度",
    **{f"{k}_shift": f"{v}: リリースが1コマずれたときの最大の変化" for k, v in (*FEATURES.items(), ("elbow_2d_deg", "2Dの骨格で測った肘の角度"))},
}
MIN_CORRELATION = 0.7


def elbow_angles(shoulder: np.ndarray, elbow: np.ndarray, wrist: np.ndarray) -> np.ndarray:
    """伸びた腕が180度。長さが0の腕と欠けた点は NaN。"""
    a, b = shoulder - elbow, wrist - elbow
    size = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)
    cos = np.divide((a * b).sum(axis=1), size, out=np.full(len(a), np.nan), where=size > 0)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def facing(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    line = right - left
    return np.degrees(np.arctan2(line[:, 2], line[:, 0]))


def _apart(a: np.ndarray, b: np.ndarray, name: str) -> np.ndarray:
    gap = np.abs(np.asarray(a) - b)
    return np.minimum(gap, 360 - gap) if "yaw" in name else gap


def _shift(values: np.ndarray, k: int, name: str) -> float:
    return float(np.max(_apart(values[[k - 1, k + 1]], values[k], name)))


def measure(document: dict, track: PoseTrack, release: int, hand: str) -> dict[str, float | None]:
    """測れない指標は None。release は元の動画のコマ番号。"""
    frames, fps, crop = document["frames"], document["fps_source"], document["preprocess"]["crop_px"]
    k = release - frames[0]["source_frame"]
    first, last = k - round(BEFORE_SEC * fps), k + round(AFTER_SEC * fps)
    if first < 0 or last >= len(frames):
        return dict.fromkeys(METRICS)
    points = np.array([[[np.nan] * 3 if p is None else p for p in f["joints"]] for f in frames], dtype=float)
    roots = np.array([[np.nan] * 3 if f["root"] is None else f["root"] for f in frames], dtype=float)
    at = {name: points[:, j] for j, name in enumerate(H36M_NAMES)}
    arm = [at[f"{hand}_{part}"] for part in ("shoulder", "elbow", "wrist")]
    front = "left" if hand == "right" else "right"
    seen = [np.array([[np.nan] * 2 if (p := joint(s.person, f"{hand}_{part}", MIN_SCORE)) is None else p for s in track.samples])
            for part in ("shoulder", "elbow", "wrist")]

    near = slice(first, last + 1)
    wrist = ((arm[2] + roots)[:, :2] + 1) / 2 * crop["side"] + [crop["x"], crop["y"]]
    length = np.linalg.norm(arm[1] - arm[0], axis=1) + np.linalg.norm(arm[2] - arm[1], axis=1)
    torso = np.nanmedian(np.linalg.norm(at["neck"], axis=1))
    calm = points[:max(0, k - round(CALM_SEC * fps)), :, 2]
    series = {
        "elbow_deg": elbow_angles(*arm),
        "foot_lead": (at[f"{front}_ankle"] - at[f"{hand}_ankle"])[:, 2] / torso,
        "shoulder_yaw_deg": facing(at["left_shoulder"], at["right_shoulder"]),
        "hip_yaw_deg": facing(at["left_hip"], at["right_hip"]),
        "trunk_forward_deg": np.degrees(np.arctan2(at["neck"][:, 2], -at["neck"][:, 1])),
        "elbow_2d_deg": elbow_angles(*seen),
    }
    values = {
        "wrist_gap_pct": np.nanmedian(np.linalg.norm(wrist - seen[2], axis=1)[near]) / prepare(track, fps).crop[2] * 100,
        "arm_ratio": np.nanmedian(length[near]) / np.nanmedian(length),
        "calm_depth_jitter": np.nanmedian(np.abs(np.diff(calm, n=2, axis=0))) / torso if len(calm) > 2 else np.nan,
        **{name: v[k] for name, v in series.items()},
        **{f"{name}_shift": _shift(v, k, name) for name, v in series.items()},
    }
    return {name: round(float(v), 4) if np.isfinite(v) else None for name, v in values.items()}


def summarize(rows: Sequence[dict[str, float | None]]) -> dict[str, dict]:
    """指標ごとの中央値、球ごとのばらつき、測れた球の数。"""
    result = {}
    for name in dict.fromkeys(k for r in rows for k in r):
        values = [r[name] for r in rows if r.get(name) is not None]
        result[name] = {"n": len(values), "median": round(float(np.median(values)), 4) if values else None,
                        "sd": round(float(np.std(values, ddof=1)), 4) if len(values) > 1 else None}
    return result


def agreement(a: Mapping[str, dict], b: Mapping[str, dict]) -> dict[str, dict]:
    """2つの推定が、球どうしの大小を同じように並べるか（順位の相関）と、値の差。一致しても正しいとは限らない。"""
    result = {}
    for name in FEATURES:
        pairs = np.array([(a[p][name], b[p][name]) for p in a if p in b and a[p].get(name) is not None and b[p].get(name) is not None])
        correlation = None
        if len(pairs) >= 4 and (np.ptp(pairs, axis=0) > 0).all():
            ranks = pairs.argsort(axis=0).argsort(axis=0)
            correlation = round(float(np.corrcoef(ranks.T)[0, 1]), 3)
        result[name] = {"n": len(pairs), "correlation": correlation,
                        "median_difference": round(float(np.median(_apart(pairs[:, 0], pairs[:, 1], name))), 4) if len(pairs) else None}
    return result


def usable(name: str, a: dict, b: dict, agree: dict) -> bool:
    """球ごとの比較に使える候補か。どちらの推定でも1コマのずれより球の差が大きく、並びも合うこと。"""
    steady = all(None not in (s[name]["sd"], s[f"{name}_shift"]["median"]) and s[f"{name}_shift"]["median"] < s[name]["sd"] for s in (a, b))
    return steady and (agree[name]["correlation"] or 0) >= MIN_CORRELATION
