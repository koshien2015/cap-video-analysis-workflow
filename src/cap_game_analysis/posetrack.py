"""役割ごとの骨格の時系列と、PR #104（scoresheet-node）が読む pose.json への書き出し。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .backends import KEYPOINT_NAMES, Person


@dataclass(frozen=True)
class PoseSample:
    frame_index: int
    timestamp: float
    track_id: int | None
    person: Person | None


@dataclass(frozen=True)
class PoseTrack:
    role: str
    samples: tuple[PoseSample, ...]

    @property
    def observed_rate(self) -> float:
        if not self.samples:
            return 0.0
        return sum(s.person is not None for s in self.samples) / len(self.samples)

    @property
    def track_ids(self) -> list[int]:
        return sorted({s.track_id for s in self.samples if s.track_id is not None})


def _keypoint(person: Person | None, k: int) -> list[float | None]:
    if person is None:
        return [None, None, 0.0]
    x, y = person.keypoints[k]
    # PR #104 は信頼度を 0〜1 で読む。モデルの値は 1 を超えることがあるので丸め、元の値は raw_scores に残す
    return [round(float(x), 2), round(float(y), 2), round(min(1.0, max(0.0, float(person.scores[k]))), 4)]


def to_pose_json(track: PoseTrack, pitch_id: str, fps: float, video_path: str, backend: dict[str, Any]) -> dict:
    frames = []
    for s in track.samples:
        frame: dict[str, Any] = {
            "frame_index": s.frame_index,
            "timestamp_sec": round(s.timestamp, 6),
            "keypoints": {name: _keypoint(s.person, k) for k, name in enumerate(KEYPOINT_NAMES)},
            # ここから下は PR #104 では読まれない追加の項目
            "track_id": s.track_id,
            "box": None if s.person is None else [round(float(v), 1) for v in s.person.box],
            "box_score": None if s.person is None else round(s.person.box_score, 4),
            "raw_scores": None if s.person is None else [round(float(v), 4) for v in s.person.scores],
        }
        frames.append(frame)
    return {
        "schema_version": 1,
        "meta": {
            "pitch_id": pitch_id,
            "fps": fps,
            "video_path": video_path,
            "adapter": "cap-game-analysis/rtmlib",
            "subject": track.role,
            "notes": [
                "frame_index と timestamp_sec は元の試合動画での番号と時刻",
                "未検出のフレームは座標を null、信頼度を 0 にしている",
            ],
            "backend": backend,
            "observed_rate": round(track.observed_rate, 4),
            "track_ids": track.track_ids,
        },
        "frames": frames,
    }


def from_pose_json(data: dict) -> PoseTrack:
    samples = []
    for f in data["frames"]:
        person = None
        if f.get("box") is not None:
            kp = np.array([[v[0] if v[0] is not None else np.nan, v[1] if v[1] is not None else np.nan]
                           for v in (f["keypoints"][n] for n in KEYPOINT_NAMES)], dtype=np.float64)
            raw = f.get("raw_scores") or [f["keypoints"][n][2] for n in KEYPOINT_NAMES]
            person = Person(tuple(f["box"]), float(f.get("box_score") or 0.0), kp, np.asarray(raw, dtype=np.float64))
        samples.append(PoseSample(f["frame_index"], f["timestamp_sec"], f.get("track_id"), person))
    return PoseTrack(data["meta"]["subject"], tuple(samples))


def joint(person: Person | None, name: str, min_score: float) -> np.ndarray | None:
    if person is None:
        return None
    k = KEYPOINT_NAMES.index(name)
    if person.scores[k] < min_score or np.isnan(person.keypoints[k]).any():
        return None
    return person.keypoints[k]


def torso_length(samples: Sequence[PoseSample], min_score: float) -> float | None:
    values = []
    for s in samples:
        parts = [joint(s.person, n, min_score) for n in ("left_shoulder", "right_shoulder", "left_hip", "right_hip")]
        if any(p is None for p in parts):
            continue
        shoulder, hip = (parts[0] + parts[1]) / 2, (parts[2] + parts[3]) / 2
        values.append(float(np.linalg.norm(shoulder - hip)))
    return float(np.median(values)) if values else None
