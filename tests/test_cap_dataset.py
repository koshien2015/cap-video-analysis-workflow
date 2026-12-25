import csv

import numpy as np
import pytest

from cap_game_analysis.cap_dataset import (BEFORE_RELEASE, INPUT, PLATE, box_size, main, negative_frames, region_of, score_detections)
from cap_game_analysis.config import MarksConfig
from cap_game_analysis.course_rows import marks_of
from cap_game_analysis.video import iter_picked, probe
from cap_game_analysis.workspace import read_json
from conftest import stamped
from test_captrack import ws  # noqa: F401
from test_course import _with_marks
from test_keyframes import RELEASE

MARKS = MarksConfig(((0.2, 0.9), (0.4, 0.9)), ((0.5, 0.5), (0.6, 0.5)))


def test_指定したコマだけを元の番号のまま読む(video_factory):
    info = probe(video_factory([stamped(i) for i in range(30)]))
    picked = [(i, int(f[0, 0, 0])) for i, f in iter_picked(info, [21, 3, 4, 5, 12, 4])]
    assert picked == [(i, i) for i in (3, 4, 5, 12, 21)]
    assert list(iter_picked(info, [])) == []


def test_切り出す範囲はベースを中心に上へ広く取る():
    x, y, side = region_of(MARKS, (1920, 1080))
    assert x + side / 2 == pytest.approx(1056, abs=1)
    assert 540 - y == pytest.approx(side * 0.75, abs=1)


@pytest.mark.parametrize("width, size", [(49, (1920, 1080)), (84, (1920, 1080)), (98, (3840, 2160))])
def test_遠くから撮った映像ほど狭く切り出しベースの幅を入力でそろえる(width, size):
    marks = MarksConfig(MARKS.rubber, ((0.5, 0.5), (0.5 + width / size[0], 0.5)))
    side = region_of(marks, size)[2]
    assert width * INPUT / side == pytest.approx(PLATE, rel=0.005)


def _moving(size, offset=(0, 0)):
    frames = []
    for k in (-1, 0, 1):
        image = np.full((96, 96, 3), 80, np.uint8)
        x, y = 48 + 14 * k + offset[0], 48 + offset[1]
        image[y - size[1] // 2:y + size[1] // 2, x - size[0] // 2:x + size[0] // 2] = 240
        frames.append(image)
    return frames


def test_枠の大きさは動いた塊から測る():
    w, h = box_size(*_moving((10, 6)))
    assert (w, h) == (pytest.approx(10, abs=2), pytest.approx(6, abs=2))


def test_動きが見えないときや離れた塊しかないときは大きさを決めない():
    still = np.full((96, 96, 3), 80, np.uint8)
    assert box_size(still, still, still) is None
    assert box_size(*_moving((10, 6), offset=(0, 25))) is None


def test_キャップの無いコマはリリースの前から選び区間の外は使わない():
    frames = negative_frames(release=100, start=0, pace=1.0)
    assert frames and max(frames) <= 100 - BEFORE_RELEASE
    assert negative_frames(release=100, start=90, pace=1.0) == []
    assert max(negative_frames(release=200, start=0, pace=2.0)) <= 200 - 2 * BEFORE_RELEASE


def test_一番確かな検出だけを読み取り点と比べる():
    truth = [(10.0, 10.0), (50.0, 50.0), (90.0, 90.0), None, None]
    found = [[(12, 10, 0.9), (40, 40, 0.5)], [(80, 50, 0.8), (50, 50, 0.6)], [(90, 90, 0.2)], [(5, 5, 0.7)], []]
    result = score_detections(truth, found, threshold=0.3, radius=6)
    assert result == {"caps": 3, "hit": 1, "wrong": 1, "missed": 1, "empty": 2, "false_alarm": 1, "median_error_px": 2.0}


def test_動画と座標から学習用の切り出しを作る(ws):  # noqa: F811
    w, video = ws
    _with_marks(w)
    w.reports.mkdir(exist_ok=True)
    with (w.reports / "cap-points.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["pitch_id", "frame_index", "x", "y"], ["pitch-0001", RELEASE + 14, 144, 100]])
    out = w.root / "dataset"
    assert main(["--out", str(w.root), "--video", str(video), "--dataset", str(out)]) == 0
    data = np.load(next(out.glob("*.npz")))
    caps = data["has_cap"]
    assert caps.sum() == 1
    assert data["images"].shape[1:] == (3, *data["images"].shape[2:4], 3)
    (index,) = np.flatnonzero(caps)
    assert data["frames"][index] == RELEASE + 14
    x, y = data["centers"][index] + data["origin"]
    assert (x, y) == (pytest.approx(144), pytest.approx(100))
    info = probe(video)
    assert tuple(data["region"]) == region_of(marks_of(w), (info.width, info.height))
    meta = read_json(next(out.glob("*.json")))
    assert meta["video_id"] and meta["caps"] == 1


def test_座標が無い試合はエラーにする(ws, capsys):  # noqa: F811
    w, video = ws
    _with_marks(w)
    assert main(["--out", str(w.root), "--video", str(video), "--dataset", str(w.root / "d")]) == 2
    assert "キャップの位置がありません" in capsys.readouterr().err
