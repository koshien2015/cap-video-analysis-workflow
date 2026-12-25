"""試合ごとの作業フォルダ。工程の結果と、その工程の入力のダイジェストを置く。

工程の入力（動画・設定・前の工程の結果）が変わっていなければ、その工程は再実行しない。
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Workspace:
    root: Path

    @property
    def detection(self) -> Path:
        return self.root / "detection"

    @property
    def pitches(self) -> Path:
        return self.root / "pitches"

    @property
    def reports(self) -> Path:
        return self.root / "reports"

    def pitch_dir(self, pitch_id: str) -> Path:
        return self.pitches / pitch_id

    def stage_file(self, stage: str) -> Path:
        return self.root / "stages" / f"{stage}.json"

    def stage_digest(self, stage: str) -> str | None:
        data = read_json(self.stage_file(stage))
        return None if data is None else data.get("digest")

    def mark_stage(self, stage: str, digest: str, info: dict[str, Any]) -> None:
        write_json(self.stage_file(stage), {"digest": digest, **info})


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def write_json(path: Path, value: Any, indent: int | None = 1) -> None:
    """一時ファイルに書いてから置き換える。途中で止まっても壊れたファイルを残さない。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            # json.dump は少しずつ書くので、大きなデータでは何倍も遅い
            f.write(json.dumps(value, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":")))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
