"""人が確かめるための一覧（review.csv）と、実行の記録（summary.json）。"""

from __future__ import annotations

import csv
import io
import platform
import sys
from pathlib import Path

from .workspace import Workspace, read_json, write_json

REVIEW_COLUMNS = (
    "pitch_id", "start_sec", "end_sec", "start_frame", "end_frame", "is_pitch", "confidence", "needs_review",
    "peak_wrist_speed", "release_frame_candidate", "reasons",
    # ここから右は人が埋める正解の欄
    "truth_is_pitch", "truth_release_frame", "memo",
)


def peak_memory_mb() -> float | None:
    try:
        import resource
    except ImportError:  # Windows
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS はバイト、Linux はキロバイト
    return round(peak / (1 << 20) if sys.platform == "darwin" else peak / 1024, 1)


def write_review(ws: Workspace) -> Path:
    events = read_json(ws.detection / "pitch-events.json")["events"]
    previous = _previous_truth(ws.reports / "review.csv")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=REVIEW_COLUMNS)
    writer.writeheader()
    for e in events:
        truth = previous.get(e["pitch_id"], {})
        writer.writerow({
            "pitch_id": e["pitch_id"], "start_sec": e["start_sec"], "end_sec": e["end_sec"],
            "start_frame": e["start_frame"], "end_frame": e["end_frame"], "is_pitch": e["is_pitch"],
            "confidence": e["confidence"], "needs_review": e["needs_review"],
            "peak_wrist_speed": e["evidence"]["peak_wrist_speed"],
            "release_frame_candidate": e["evidence"]["release_frame_candidate"],
            "reasons": " / ".join(e["reasons"]),
            **{k: truth.get(k, "") for k in ("truth_is_pitch", "truth_release_frame", "memo")},
        })
    path = ws.reports / "review.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Excel で開いても文字化けしないよう BOM を付ける
    path.write_text("﻿" + buf.getvalue(), encoding="utf-8", newline="")
    return path


def _previous_truth(path: Path) -> dict[str, dict[str, str]]:
    """再実行で人が書いた正解の欄を消さない。"""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {row["pitch_id"]: row for row in csv.DictReader(f)}


def write_summary(ws: Workspace, stages: list, backend: dict | None, video: dict) -> Path:
    events = (read_json(ws.detection / "pitch-events.json") or {}).get("events", [])
    path = ws.reports / "summary.json"
    write_json(path, {
        "video": video,
        "candidates": len(events),
        "pitches": sum(bool(e["is_pitch"]) for e in events),
        "needs_review": sum(bool(e["needs_review"]) for e in events),
        "stages": [{"stage": s.stage, "skipped": s.skipped, "seconds": round(s.seconds, 2), **s.detail} for s in stages],
        "peak_memory_mb": peak_memory_mb(),
        "backend": backend,
        "platform": {"system": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
        "notes": [
            "投球かどうかの判定と区間は、正解データでの評価をまだしていない",
            "重みの学習データの利用条件は backend.licence_checked で示す",
        ],
    })
    return path
