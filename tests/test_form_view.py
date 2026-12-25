import json

import cv2
import numpy as np
import pytest

from cap_game_analysis.backends import KEYPOINT_NAMES
from cap_game_analysis.form_view import ABOVE, AFTER, BEFORE, SPAN, TILE, crop, main, normalized_frames
from cap_game_analysis.render import VideoSink
from helpers import person, read_image
from cap_game_analysis.posetrack import PoseSample, PoseTrack
from test_form import ws  # noqa: F401
from test_keyframes import RELEASE


def _video(ws, frames=70, name="overlay.mp4"):
    sink = VideoSink(ws.pitch_dir("pitch-0001") / name, 320, 240, 30, 1)
    for i in range(frames):
        # 圧縮による数階調のずれと、隣のフレームへのずれを区別する。
        sink.write(np.full((240, 320, 3), 255 if i == RELEASE else 0, np.uint8))
    sink.close()


def test_骨格は腰を原点に胴の長さで揃える():
    samples = tuple(PoseSample(i, i / 30, 1, person(dx=i, dy=2 * i)) for i in range(90))
    frames = normalized_frames(PoseTrack("pitcher", samples), 85, 60.0)
    assert len(frames) == BEFORE + AFTER + 1
    assert frames[0] == frames[BEFORE]  # 位置が動いても姿勢は同じ
    assert frames[0][KEYPOINT_NAMES.index("left_shoulder")] == [-0.25, -1.0]
    assert frames[-1] is None  # 区間の外


def test_切り出しは腰が決まった位置に来る():
    image = np.zeros((240, 320, 3), np.uint8)
    cv2.circle(image, (100, 120), 4, (255, 255, 255), -1)
    tile = crop(image, np.array([100.0, 120.0]), 60.0)
    ys, xs = np.nonzero(tile[:, :, 0] > 128)
    assert xs.mean() == pytest.approx(TILE[0] / 2, abs=1.5)
    assert ys.mean() == pytest.approx(TILE[1] * ABOVE / SPAN[1], abs=1.5)


def test_リリースの画像が決まった位置に入る(ws):  # noqa: F811
    _video(ws)
    (ws.reports / "pitch-results.csv").write_text(
        "pitch_id,outcome,pitch_type,memo\npitch-0001,ball,2,\n", encoding="utf-8")
    assert main(["--out", str(ws.root)]) == 0
    page = (ws.reports / "form-view.html").read_text(encoding="utf-8")
    data = json.loads(page.split('id="data">')[1].split("</script>")[0])
    assert (data["rows"][0]["type"], data["rows"][0]["group"]) == ("スライダー", "ball")
    sheet = read_image(ws.reports / data["rows"][0]["sheet"])
    row, column = divmod(BEFORE, data["columns"])
    centre = sheet[int((row + ABOVE / SPAN[1]) * TILE[1]), int((column + 0.5) * TILE[0])]
    assert centre.mean() > 240


def test_骨格の無い動画には投手の骨格を重ねて載せる(ws):  # noqa: F811
    from cap_game_analysis.clips import drawn_frames
    from cap_game_analysis.pitches import iter_pitches

    pitch = next(iter_pitches(ws))
    def colour(name):
        _video(ws, name=name)
        ((index, image),) = drawn_frames(ws, "pitch-0001", pitch.start_frame, pitch.start_frame + 5, pitch.start_frame + 6, pitch.track)
        assert index == pitch.start_frame + 5
        return int(np.ptp(image.astype(int), axis=2).max())
    assert colour("overlay.mp4") < 30 < colour("clip.mp4")  # 両方あれば、骨格の無い方を使う


def test_動画が無ければ止まる(ws, capsys):  # noqa: F811
    assert main(["--out", str(ws.root)]) == 2
    assert "clip.mp4" in capsys.readouterr().err
