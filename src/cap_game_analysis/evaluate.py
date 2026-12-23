"""人が付けた正解（reports/truth.csv）と比べて、投球の検出と判定の精度を出す。"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median

from .workspace import Workspace, read_json, write_json


class TruthError(ValueError):
    pass


NOT_VISIBLE = "none"


def read_release_frames(path: Path) -> dict[str, int]:
    """pitch_id と release_frame の CSV。空欄と「分からない」の球は除く。"""
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["pitch_id"]: (r["release_frame"] or "").strip() for r in csv.DictReader(f)}
    result = {}
    for pid, value in rows.items():
        if value and value != NOT_VISIBLE:
            try:
                result[pid] = int(value)
            except ValueError as exc:
                raise TruthError(f"{pid} のリリースのフレームが数ではありません: {path}") from exc
    return result


@dataclass(frozen=True)
class Truth:
    labels: dict[str, bool]
    """区間ごとの正解。分からない区間は含めない"""
    release: dict[str, int]
    missed: int
    """候補に入らなかった投球の数"""
    unsure: int


def read_truth(path: Path) -> Truth:
    if not path.is_file():
        raise TruthError(f"正解のファイルがありません: {path}（reports/index.html で書き出して置いてください）")
    labels: dict[str, bool] = {}
    release: dict[str, int] = {}
    missed = unsure = 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            pid, value = row["pitch_id"], (row.get("truth_is_pitch") or "").strip()
            if pid == "missed":
                missed = int(value or 0)
            elif value in ("1", "0"):
                labels[pid] = value == "1"
                frame = (row.get("truth_release_frame") or "").strip()
                if frame:
                    release[pid] = int(frame)
            else:
                unsure += 1
    return Truth(labels, release, missed, unsure)


def read_events(ws: Workspace) -> dict:
    data = read_json(ws.detection / "pitch-events.json")
    if data is None:
        raise TruthError(f"解析の結果がありません: {ws.root}（先に analyze-game を実行してください）")
    return data


def true_pitch_ids(ws: Workspace, events: list[dict]) -> list[str]:
    """人が投球とした区間。正解がまだ無ければ、判定が投球の区間。"""
    path = ws.reports / "truth.csv"
    if path.is_file():
        labels = read_truth(path).labels
        return [e["pitch_id"] for e in events if labels.get(e["pitch_id"])]
    return [e["pitch_id"] for e in events if e["is_pitch"]]


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


@dataclass(frozen=True)
class Evaluation:
    labelled: int
    unsure: int
    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int
    missed_by_detection: int
    precision: float | None
    recall_of_verify: float | None
    """候補のうち本当の投球を、判定がどれだけ拾ったか"""
    recall_of_detection: float | None
    """本当の投球のうち、候補に入った割合（候補に無かった投球の数を使う）"""
    recall_end_to_end: float | None
    f1: float | None
    release_error_frames: dict | None


def evaluate(ws: Workspace, truth: Truth) -> Evaluation:
    events = {e["pitch_id"]: e for e in read_events(ws)["events"]}
    unknown = set(truth.labels) - set(events)
    if unknown:
        raise TruthError(f"候補に無い区間の正解があります: {', '.join(sorted(unknown)[:5])}（別の実行の truth.csv では？）")
    tp = fp = fn = tn = 0
    for pid, is_pitch in truth.labels.items():
        predicted = bool(events[pid]["is_pitch"])
        tp += predicted and is_pitch
        fp += predicted and not is_pitch
        fn += (not predicted) and is_pitch
        tn += (not predicted) and not is_pitch
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision and recall else None
    errors = [
        abs(events[pid]["evidence"]["release_frame_candidate"] - frame)
        for pid, frame in truth.release.items()
        if truth.labels.get(pid) and events[pid]["evidence"]["release_frame_candidate"] is not None
    ]
    release = None if not errors else {
        "count": len(errors), "median": median(errors), "max": max(errors),
        "within_2": _ratio(sum(e <= 2 for e in errors), len(errors)),
        "within_5": _ratio(sum(e <= 5 for e in errors), len(errors)),
    }
    pitches = tp + fn
    return Evaluation(
        labelled=len(truth.labels), unsure=truth.unsure,
        true_positive=tp, false_positive=fp, false_negative=fn, true_negative=tn,
        missed_by_detection=truth.missed,
        precision=precision, recall_of_verify=recall,
        recall_of_detection=_ratio(pitches, pitches + truth.missed),
        recall_end_to_end=_ratio(tp, pitches + truth.missed),
        f1=f1, release_error_frames=release,
    )


def write_evaluation(ws: Workspace) -> Path:
    result = evaluate(ws, read_truth(ws.reports / "truth.csv"))
    config = read_json(ws.root / "config.used.json") or {}
    path = ws.reports / "evaluation.json"
    write_json(path, {
        **asdict(result),
        # 設定やモデルを変えたときに比べられるよう、何で出した結果かを残す
        "stages": {s: ws.stage_digest(s) for s in ("detect", "pose", "verify")},
        "verify_config": config.get("verify"),
        "activity_config": config.get("activity"),
        "models": config.get("models"),
    })
    return path
