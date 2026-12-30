"""正解の3Dが無いときに、リリース付近の推定の信頼性を測る。3Dの誤差ではない。"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from ..posetrack import PoseTrack, joint
from .lifting import MIN_SCORE
from .skeleton import H36M_NAMES

QUALITY_VERSION = "quality/0.1"
BEFORE_SEC, AFTER_SEC = 0.17, 0.07
"""リリース付近とみなす範囲"""
CALM_SEC = 0.6
"""リリースよりこれ以上前を、静かな場面とみなす"""

METRICS = {
    "wrist_gap_pct": "投げる手首と2Dの差の中央値（切り抜きの一辺に対する%）",
    "arm_ratio": "投げる腕の長さ（球の全体の中央値に対する比）",
    "calm_depth_jitter": "静かな場面での、奥行きのコマごとの揺れ（胴長に対する比）",
    "elbow_deg": "リリースの肘の角度",
    "elbow_shift_deg": "リリースが1コマずれたときの、肘の角度の最大の変化",
    "elbow_2d_deg": "2Dの骨格で測った、リリースの肘の角度",
    "elbow_2d_shift_deg": "2Dの骨格で測った、1コマずれたときの最大の変化",
}


def elbow_angles(shoulder: np.ndarray, elbow: np.ndarray, wrist: np.ndarray) -> np.ndarray:
    """伸びた腕が180度。長さが0の腕と欠けた点は NaN。"""
    a, b = shoulder - elbow, wrist - elbow
    size = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)
    cos = np.divide((a * b).sum(axis=1), size, out=np.full(len(a), np.nan), where=size > 0)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def _shift(angles: np.ndarray, k: int) -> float:
    return float(np.max(np.abs(angles[[k - 1, k + 1]] - angles[k])))


def measure(document: dict, track: PoseTrack, release: int, hand: str) -> dict[str, float | None]:
    """測れない指標は None。release は元の動画のコマ番号。"""
    frames, fps, crop = document["frames"], document["fps_source"], document["preprocess"]["crop_px"]
    k = release - frames[0]["source_frame"]
    first, last = k - round(BEFORE_SEC * fps), k + round(AFTER_SEC * fps)
    if first < 0 or last >= len(frames):
        return dict.fromkeys(METRICS)
    points = np.array([[[np.nan] * 3 if p is None else p for p in f["joints"]] for f in frames], dtype=float)
    roots = np.array([[np.nan] * 3 if f["root"] is None else f["root"] for f in frames], dtype=float)
    arm = [points[:, H36M_NAMES.index(f"{hand}_{part}")] for part in ("shoulder", "elbow", "wrist")]
    seen = [np.array([[np.nan] * 2 if (p := joint(s.person, f"{hand}_{part}", MIN_SCORE)) is None else p for s in track.samples])
            for part in ("shoulder", "elbow", "wrist")]

    near = slice(first, last + 1)
    wrist = ((arm[2] + roots)[:, :2] + 1) / 2 * crop["side"] + [crop["x"], crop["y"]]
    length = np.linalg.norm(arm[1] - arm[0], axis=1) + np.linalg.norm(arm[2] - arm[1], axis=1)
    torso = np.nanmedian(np.linalg.norm(points[:, H36M_NAMES.index("neck")], axis=1))
    calm = points[:max(0, k - round(CALM_SEC * fps)), :, 2]
    angles, flat = elbow_angles(*arm), elbow_angles(*seen)
    values = {
        "wrist_gap_pct": np.nanmedian(np.linalg.norm(wrist - seen[2], axis=1)[near]) / crop["side"] * 100,
        "arm_ratio": np.nanmedian(length[near]) / np.nanmedian(length),
        "calm_depth_jitter": np.nanmedian(np.abs(np.diff(calm, n=2, axis=0))) / torso if len(calm) > 2 else np.nan,
        "elbow_deg": angles[k], "elbow_shift_deg": _shift(angles, k),
        "elbow_2d_deg": flat[k], "elbow_2d_shift_deg": _shift(flat, k),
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
