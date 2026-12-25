"""1球ごとに切り出した動画。

clip.mp4 は元の映像のままで、骨格と軌道は見る側で重ねる。
overlay.mp4 は、骨格を描き込んでいた頃の動画。切り出し直すまでは、これを使う。
どちらも k 番目が、元の動画の start_frame + k のフレーム。
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import cv2
import numpy as np

from .evaluate import TruthError
from .posetrack import PoseTrack
from .render import ROLE_COLORS, draw_person
from .workspace import Workspace

CLIP, BURNED = "clip.mp4", "overlay.mp4"


def clip_path(directory: Path) -> Path:
    """どちらも無ければ CLIP の場所を返す。"""
    burned = directory / BURNED
    return burned if burned.is_file() and not (directory / CLIP).is_file() else directory / CLIP


def drawn_frames(ws: Workspace, pid: str, start: int, first: int, last: int, track: PoseTrack) -> Iterator[tuple[int, np.ndarray]]:
    """first から last の手前までの、（元の動画での番号, 投手の骨格を重ねた画像）。"""
    path, found = clip_path(ws.pitch_dir(pid)), False
    people = {} if path.name == BURNED else {s.frame_index: s.person for s in track.samples if s.person is not None}
    video = cv2.VideoCapture(str(path))
    try:
        for index in range(start, last):
            ok, image = video.read()
            if not ok:
                break
            if index < first:
                continue
            if index in people:
                draw_person(image, people[index], ROLE_COLORS["pitcher"], None)
            found = True
            yield index, image
    finally:
        video.release()
    if not found:
        raise TruthError(f"{pid} の動画（{CLIP}）が読めません（analyze-game を render まで実行してください）")
