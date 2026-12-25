import numpy as np
import pytest

from cap_game_analysis.cap_cli import main, run
from cap_game_analysis.cap_dataset import INPUT
from cap_game_analysis.cap_detector import FIRST, LAST, locate, prepare
from cap_game_analysis.course import read_points
from cap_game_analysis.course_cli import sheet_main
from cap_game_analysis.course_rows import build_rows
from cap_game_analysis.inputs import all_points
from cap_game_analysis.workspace import Workspace, read_json
from test_captrack import ws  # noqa: F401
from test_course import _with_marks
from test_keyframes import RELEASE

REGION = (100, 50, 448)


def _frames(step, last=45, cap=True):
    frames = {}
    for k in range(-2, last * step):
        image = np.full((600, 700, 3), 90, np.uint8)
        if cap:
            x, y = _at(k / step)
            image[round(y) - 4:round(y) + 5, round(x) - 4:round(x) + 5] = 240
        frames[k] = image
    return frames


def _at(t):
    return 200 + 12 * t, 150 + 4 * t + 0.2 * t * t


class Bright:
    """差の画像で最も明るい所を返す、モデルの代わり。"""

    def __call__(self, images):
        result = []
        for image in images:
            moved = np.minimum(image[1], image[2])
            y, x = np.argwhere(moved >= moved.max() - 2).mean(axis=0)
            result.append((x + 0.5, y + 0.5, 0.3 if moved.max() > 140 else 0.0))
        return result


@pytest.mark.parametrize("region", [REGION, (120, 60, 293), (80, 40, 502)])
def test_入力は範囲を拡大した今のコマと前後との差(region):
    frames = _frames(1)
    image = prepare(frames, 5, 1, region)
    zoom = INPUT / region[2]
    assert image.shape == (3, INPUT, INPUT) and image.dtype == np.float32
    assert image[1, -1, -1] == 128 and image[2, -1, -1] == 128
    x, y = _at(5)
    assert image[1, round((y - region[1]) * zoom), round((x - region[0]) * zoom)] > 180


@pytest.mark.parametrize("region", [REGION, (150, 100, 330)])
@pytest.mark.parametrize("fps, step", [(30, 1), (60, 2)])
def test_fpsや倍率が違っても同じ時刻のコマから元の動画の位置を返す(fps, step, region):
    points = locate(_frames(step), region, fps, Bright())
    assert min(points) >= FIRST * step and max(points) <= LAST * step
    assert len(points) >= 12
    for offset, (x, y) in points.items():
        assert (x, y) == pytest.approx(_at(offset / step), abs=1.5)


def test_キャップが写っていなければ何も返さない():
    assert locate(_frames(1, cap=False), REGION, 30, Bright()) == {}
    assert locate({}, REGION, 30, Bright()) == {}


@pytest.fixture
def game(ws):  # noqa: F811
    w, video = ws
    _with_marks(w)
    w.reports.mkdir(exist_ok=True)
    return w, video


def _moving(images):
    """1回の呼び出しごとに、右へ進む点を返す。"""
    _moving.count += len(images)
    return [(100 + 40.0 * (_moving.count - len(images) + i), 400.0, 0.6) for i in range(len(images))]


def test_モデルの位置をCSVに書きコースの集計に使う(game):
    w, video = game
    _moving.count = 0
    lines = []
    run(w, video, lines.append, _moving)
    points = read_points(w.reports / "cap-auto.csv")["pitch-0001"]
    assert min(points) == RELEASE + FIRST
    assert "1/1球" in lines[-1]
    cap = read_json(w.pitch_dir("pitch-0001") / "cap.json")
    assert cap["plate_found"] and cap["points"][-1]["frame_index"] == max(points)
    assert sheet_main(["--out", str(w.root), "--video", str(video), "--missing"]) == 0
    assert not (w.reports / "cap-sheets" / "pitch-0001.png").exists()
    assert [r["pitch_id"] for r in build_rows(w)] == ["pitch-0001"]


def test_軌道が決まらない球は位置を書かずに知らせ読み取り用の画像を作る(game):
    w, video = game
    lines = []
    run(w, video, lines.append, lambda images: [(200.0, 200.0, 0.9)] * len(images))
    assert read_points(w.reports / "cap-auto.csv") == {}
    assert "決まらなかった球: pitch-0001" in lines[-1]
    assert sheet_main(["--out", str(w.root), "--video", str(video), "--missing"]) == 0
    assert (w.reports / "cap-sheets" / "pitch-0001.png").is_file()


def test_読み取った球はモデルの位置より優先する(tmp_path):
    head = "pitch_id,frame_index,x,y\n"
    w = Workspace(tmp_path)
    w.reports.mkdir()
    (w.reports / "cap-auto.csv").write_text(head + "pitch-0001,10,1,1\npitch-0001,11,2,2\npitch-0002,20,3,3\n", encoding="utf-8")
    assert set(all_points(w)) == {"pitch-0001", "pitch-0002"}
    (w.reports / "cap-points.csv").write_text(head + "pitch-0001,10,9,9\n", encoding="utf-8")
    assert all_points(w) == {"pitch-0001": {10: (9, 9)}, "pitch-0002": {20: (3, 3)}}


def test_モデルが無ければ終了コード2(game, capsys):
    w, video = game
    assert main(["--out", str(w.root), "--video", str(video), "--detector", str(w.root / "none.onnx")]) == 2
    assert "見つかりません" in capsys.readouterr().err
