import numpy as np
import pytest

from cap_game_analysis.video import VideoError, fingerprint, iter_frames, iter_picked, probe
from conftest import stamped, write_turned


def test_番号は先頭から順にデコードした順で時刻は先頭を0とする(video_factory):
    path = video_factory([stamped(i) for i in range(40)], fps=30)
    info = probe(path)
    assert info.frame_count == 40
    assert info.timestamps[0] == 0
    assert info.time_of(30) == pytest.approx(1.0, abs=1e-3)
    seen = [(index, int(frame[0, 0, 0])) for index, frame in iter_frames(info)]
    assert seen == [(i, i) for i in range(40)]


def test_縮小とグレースケールで読める(video_factory):
    info = probe(video_factory([stamped(i, 640, 480) for i in range(3)]))
    shapes = [f.shape for _, f in iter_frames(info, long_edge=320, gray=True)]
    assert shapes == [(240, 320)] * 3


def test_範囲外の番号の時刻はfpsから求める(video_factory):
    info = probe(video_factory([stamped(i) for i in range(3)], fps=10))
    assert info.time_of(20) == pytest.approx(2.0)


def test_無い動画はわかるエラーにする(tmp_path):
    with pytest.raises(VideoError, match="見つかりません"):
        probe(tmp_path / "none.mp4")


def test_指紋は中身が変われば変わる(tmp_path):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(b"x" * 3_000_000)
    b.write_bytes(b"x" * 2_999_999 + b"y")
    assert fingerprint(a) != fingerprint(b)
    assert fingerprint(a) == fingerprint(a)


def test_横倒しで記録した縦の動画は起こした向きで読む(tmp_path):
    upright = [stamped(i, 240, 320) for i in range(6)]
    info = probe(write_turned(tmp_path / "phone.mov", upright))
    assert (info.width, info.height) == (240, 320)
    assert all(np.array_equal(frame, upright[i]) for i, frame in iter_frames(info))
    assert [(i, int(frame[0, 0, 0])) for i, frame in iter_picked(info, [1, 4])] == [(1, 1), (4, 4)]
    assert [f.shape for _, f in iter_frames(info, long_edge=160, gray=True)] == [(160, 120)] * 6
