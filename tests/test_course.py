import csv
import json
import shutil

import numpy as np
import pytest

from cap_game_analysis.config import ConfigError, MarksConfig, parse_config
from cap_game_analysis.camera import PLATE_M, RUBBER_M, Camera, solve_camera
from cap_game_analysis.course import (CapPosition, Zone, _at_sweep, correlation, in_zone, needed_pitches, position_at, read_bounces,
                                      read_points, relate)
from cap_game_analysis.course_cli import main, sheet_main
from cap_game_analysis.course_rows import frame_size
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.workspace import Workspace, read_json, write_json
from test_captrack import ws  # noqa: F401
from test_keyframes import RELEASE

SIZE = (1920, 1080)
CAMERA = Camera(2500, (1.6, -13.5, 1.4), (-0.23, 0.1, 0.0), SIZE)
CORNERS = np.array([(-RUBBER_M / 2, -9.22, 0), (RUBBER_M / 2, -9.22, 0), (-PLATE_M / 2, 0, 0), (PLATE_M / 2, 0, 0)])
SEEN = [tuple(p) for p in (CAMERA.project(CORNERS) / SIZE).tolist()]
MARKS = MarksConfig((SEEN[0], SEEN[1]), (SEEN[2], SEEN[3]))


def test_読んだコマの間は直線で補い外は少しだけ延ばす():
    points = {10: (100.0, 50.0), 12: (120.0, 60.0)}
    assert position_at(points, 11) == CapPosition(110, 55, False)
    assert position_at(points, 13) == CapPosition(130, 65, True)
    assert position_at(points, 16) is None
    assert position_at(points, 7) is None
    assert position_at({10: (1.0, 1.0)}, 11) is None
    assert position_at({}, 11) is None


def test_長く途切れた区間は補わない():
    assert position_at({1: (0.0, 0.0), 9: (80.0, 0.0)}, 5) is None


def test_投手板とベースの見え方からカメラの位置を求め画面上の点を距離に直す():
    camera = solve_camera(MARKS, SIZE)
    assert camera.error < 1
    for point in ([0.3, 0, 1.0], [-0.5, 0, 0.4]):
        assert camera.at_depth(CAMERA.project(np.array(point))[0], 0) == pytest.approx(point, abs=0.02)
    foot = [0.1, -9.0, 0.08]
    assert camera.at_height(CAMERA.project(np.array(foot))[0], 0.08) == pytest.approx(foot, abs=0.05)


@pytest.mark.parametrize("focal, x, yaw", [(1400, 0.5, -0.05), (2500, 1.0, -0.12), (2000, 0.3, -0.03)])
def test_縦の映像でも横と同じ精度でカメラの位置を求める(focal, x, yaw):
    found = []
    for size in (SIZE, SIZE[::-1]):
        true = Camera(focal, (x, -14.5, 1.6), (yaw, 0.1, 0.02), size)
        seen = true.project(CORNERS) / size
        assert ((0 < seen) & (seen < 1)).all()
        camera = solve_camera(MarksConfig((tuple(seen[0]), tuple(seen[1])), (tuple(seen[2]), tuple(seen[3]))), size)
        found.append([*camera.position, *camera.angles, camera.focal / 1000])
    assert found[1] == pytest.approx(found[0], abs=1e-3)


def test_位置の書き間違いでカメラが決まらなければ知らせる():
    with pytest.raises(ConfigError):
        solve_camera(MarksConfig(((0.1, 0.2), (0.9, 0.9)), ((0.2, 0.9), (0.3, 0.1))), SIZE)


def test_ゾーンの内外はメートルで判定する():
    zone = Zone(bottom=0.5, top=1.0)
    assert in_zone((0.25, 0.7), zone)
    assert not in_zone((0.3, 0.7), zone)
    assert not in_zone((0.0, 1.1), zone)


def test_設定の投手板とベースの位置を確かめる():
    good = {"rubber": [[0.2, 0.9], [0.4, 0.9]], "plate": [[0.6, 0.5], [0.7, 0.5]]}
    assert parse_config({"marks": good}).marks == MarksConfig(((0.2, 0.9), (0.4, 0.9)), ((0.6, 0.5), (0.7, 0.5)))
    assert parse_config({"marks": {**good, "arrival_sec": 0.4}}).marks.arrival_sec == 0.4
    assert parse_config({}).marks is None
    for bad in ({"plate": good["plate"]}, {**good, "z": 1}, {**good, "plate": [[0.7, 0.5], [0.6, 0.5]]}, {**good, "distance_m": 0},
                {**good, "plate": [[0.6, 1.5], [0.7, 0.5]]}, [1]):
        with pytest.raises(ConfigError):
            parse_config({"marks": bad})


def test_姿勢は腕の動きの進み具合でそろえコマの間を補う():
    frames = {k: {"reach": 10.0 * k, "lean": float(k)} for k in range(6)}
    assert _at_sweep(frames, 1, 0.5)["lean"] == pytest.approx(2.5)
    assert _at_sweep({k: {**v, "reach": -v["reach"]} for k, v in frames.items()}, -1, 0.5)["lean"] == pytest.approx(2.5)
    assert _at_sweep({0: frames[0]}, 1, 0.5) is None


def test_軌道のCSVの誤りを知らせる(tmp_path):
    path = tmp_path / "cap-points.csv"
    path.write_text("pitch_id,frame_index,x,y\npitch-0001,10,1.5,2\n", encoding="utf-8")
    assert read_points(path) == {"pitch-0001": {10: (1.5, 2.0)}}
    for body in ("pitch-0001,a,1,2", "pitch-0001,10,nan,2", "p1,10,1,2", "pitch-0001,10,1,2\npitch-0001,10,1,3"):
        path.write_text("pitch_id,frame_index,x,y\n" + body + "\n", encoding="utf-8")
        with pytest.raises(TruthError):
            read_points(path)
    path.write_text("pitch_id,x\n", encoding="utf-8")
    with pytest.raises(TruthError):
        read_points(path)


def test_関係のある数値だけを拾う():
    rng = np.random.default_rng(0)
    x = rng.normal(size=20)
    metrics = {"none": rng.normal(size=20), "real": x + rng.normal(size=20) * 0.2}
    found = {(r.axis, r.metric): r for r in relate(metrics, {"x": x, "z": rng.normal(size=20)})}
    assert found["x", "real"].p < 0.05 and found["x", "real"].r > 0.8
    assert found["x", "none"].p > 0.05
    assert found["x", "real"].p >= found["x", "real"].p_alone


def test_打者の左右の違いだけで出る相関はそろえると消える():
    side = np.repeat([0, 1], 20)
    rng = np.random.default_rng(1)
    a, b = side * 9 + rng.normal(size=40), side * 9 + rng.normal(size=40)
    assert correlation(a, b) > 0.6
    assert abs(correlation(a, b, side)) < 0.35


def test_欠けた値を除き同じ値は同じ順位にする():
    assert correlation(np.array([1, 2, np.nan, 3]), np.array([1, 2, 9, 3.0])) == pytest.approx(1)
    assert correlation(np.ones(4), np.arange(4.0)) == 0


def test_球が足りなければ関係を出さない():
    assert relate({"a": np.arange(5.0)}, {"x": np.arange(5.0)}) == []


def test_必要な球数は弱い関係ほど多い():
    assert needed_pitches(0.5, 1) == 30
    assert needed_pitches(0.3, 1) > needed_pitches(0.5, 1)
    assert needed_pitches(0.5, 18) > needed_pitches(0.5, 1)


def _with_marks(w):
    config = read_json(w.root / "config.used.json")
    write_json(w.root / "config.json", {**{k: v for k, v in config.items() if k != "game_id"},
                                        "marks": {"rubber": MARKS.rubber, "plate": MARKS.plate}})


def test_動画から読み取り用の画像を作り軌道のCSVから集計する(ws):  # noqa: F811
    w, video = ws
    _with_marks(w)
    assert sheet_main(["--out", str(w.root), "--video", str(video)]) == 0
    assert (w.reports / "cap-sheets" / "pitch-0001.png").is_file()
    index = json.loads((w.reports / "cap-sheets" / "index.json").read_text(encoding="utf-8"))
    assert index["width"] == 320 and index["pitches"]["pitch-0001"]["release_frame"] == RELEASE
    with (w.reports / "cap-points.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["pitch_id", "frame_index", "x", "y"],
                                 ["pitch-0001", RELEASE + 14, 144, 100], ["pitch-0001", RELEASE + 16, 144, 104]])
    assert main(["--out", str(w.root)]) == 0
    with (w.reports / "course.csv").open(encoding="utf-8-sig", newline="") as f:
        row = next(csv.DictReader(f))
    width, height = index["width"], index["height"]
    expected = solve_camera(MARKS, (width, height)).at_depth((144, 102), 0)
    assert float(row["course_x_m"]) == pytest.approx(expected[0], abs=1e-3)
    assert float(row["course_z_m"]) == pytest.approx(expected[2], abs=1e-3)
    assert "コースとフォーム" in (w.reports / "course.html").read_text(encoding="utf-8")


def _row(i, side, lean, course, error=0.1, game="g1"):
    from cap_game_analysis.course_cli import CHECK_FRACTIONS, CHECK_SHIFTS, LABELS, SWEEP_FRACTION
    values = {**dict.fromkeys(LABELS, None), "lean": lean}
    return {"game": game, "bounced": course is None, "pitch_id": f"pitch-{i:04d}", "pitch_type": "ストレート", "outcome": "ボール", "group": "ball", "side": side,
            "courses": dict.fromkeys((0, *CHECK_SHIFTS), course), "zone": Zone(0.5, 1.0),
            "values": dict.fromkeys((SWEEP_FRACTION, *CHECK_FRACTIONS), values), "moved": [{**values, "lean": lean + error}]}


def test_ページに左右打者別のコースと見つかった関係を書く():
    from cap_game_analysis.course_cli import SWEEP_FRACTION, analyze
    from cap_game_analysis.course_page import render
    rows = [_row(i, "右打者" if i % 2 else "左打者", float(i), (i / 20 - 0.5, 0.5 + (i * 7 % 11) / 20)) for i in range(20)]
    page = render("試合", [("投手A", rows, analyze(rows))], SWEEP_FRACTION)
    assert "右打者（10球）" in page and "左打者（10球）" in page
    assert "「体の傾き」の値が大きい球ほど、右に行っています" in page
    shaky = [{**r, "moved": [{**r["moved"][0], "lean": r["moved"][0]["lean"] + 50}]} for r in rows]
    page = render("試合", [("投手A", shaky, analyze(shaky))], SWEEP_FRACTION)
    assert "右に行っています" not in page and "関係があるとは言えません" in page
    few = render("試合", [("投手A", rows[:3], analyze(rows[:3]))], SWEEP_FRACTION)
    assert "球が少なく" in few


def test_床に着いた後の最初のコマを読む(tmp_path):
    path = tmp_path / "cap-points.csv"
    path.write_text("pitch_id,frame_index,x,y,bounced\npitch-0001,12,1,2,1\npitch-0001,11,1,2,1\npitch-0001,10,1,2,\npitch-0002,10,1,2,0\n",
                    encoding="utf-8")
    assert read_bounces(path) == {"pitch-0001": 11}
    path.write_text("pitch_id,frame_index,x,y\npitch-0001,12,1,2\n", encoding="utf-8")
    assert read_bounces(path) == {}
    path.write_text("pitch_id,frame_index,x,y,bounced\npitch-0001,12,1,2,yes\n", encoding="utf-8")
    with pytest.raises(TruthError):
        read_bounces(path)


def test_試合の間の差だけで出る相関は試合をそろえると消える():
    game = np.repeat([0, 1], 20)
    rng = np.random.default_rng(1)
    a, b = game * 9 + rng.normal(size=40), game * 9 + rng.normal(size=40)
    assert relate({"a": a}, {"x": b})[0].p < 0.05
    assert relate({"a": a}, {"x": b}, game)[0].p > 0.05


def test_試合ごとに足りなくても合わせれば関係を拾う():
    game, x = np.repeat([0, 1], 6), np.tile(np.arange(6.0), 2)
    course = x + game * -50
    assert relate({"a": x[:6]}, {"x": course[:6]}) == []
    found = relate({"a": x}, {"x": course}, game)[0]
    assert found.r == pytest.approx(1) and found.p < 0.05


def test_1球しか無い試合は球数に数えない():
    assert relate({"a": np.arange(8.0)}, {"x": np.arange(8.0)}, np.arange(8)) == []


def test_複数の試合とバウンドした球をページに書く():
    from cap_game_analysis.course_cli import SWEEP_FRACTION, analyze
    from cap_game_analysis.course_page import render
    rows = [_row(i, "右打者" if i % 4 < 2 else "左打者", i + 100.0 * (i % 2), (i / 20 - 0.5 - 3 * (i % 2), 0.5 + (i * 7 % 11) / 20),
                 game=f"g{i % 2}") for i in range(20)]
    page = render("2試合", [("投手A", rows + [_row(20, "右打者", 1.0, None, game="g0")], analyze(rows))], SWEEP_FRACTION)
    assert "g0 11球、g1 10球" in page and "床に着いた1球" in page and "試合ごとの中央値との差" in page
    assert "「体の傾き」の値が大きい球ほど、右に行っています" in page


def _read_game(w, video, bounced=""):
    _with_marks(w)
    assert sheet_main(["--out", str(w.root), "--video", str(video)]) == 0
    with (w.reports / "cap-points.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["pitch_id", "frame_index", "x", "y", "bounced"], ["pitch-0001", RELEASE + 14, 144, 100, bounced],
                                 ["pitch-0001", RELEASE + 16, 144, 104, bounced]])


def test_投球練習は位置を読んであっても集計しない(ws):  # noqa: F811
    w, video = ws
    _read_game(w, video)
    assert main(["--out", str(w.root)]) == 0
    (w.reports / "pitch-results.csv").write_text("pitch_id,outcome,pitch_type,memo\npitch-0001,no_batter,,\n", encoding="utf-8")
    assert main(["--out", str(w.root)]) == 2


def test_全試合を同じ人ごとに合わせる(ws, tmp_path):  # noqa: F811
    w, video = ws
    assert main(["--workspace", str(tmp_path / "all")]) == 2
    for name, bounced in (("a", ""), ("b", "1")):
        root = tmp_path / "all" / "games" / name
        shutil.copytree(w.root, root)
        game = Workspace(root)
        _read_game(game, video, bounced)
        config = read_json(root / "config.json")
        write_json(root / "config.json", {**config, "pitchers": [{"name": f"投手{name}", "from_pitch": "pitch-0001", "person": "self"}]})
    assert main(["--workspace", str(tmp_path / "all")]) == 0
    out = tmp_path / "all" / "course"
    with (out / "course.csv").open(encoding="utf-8-sig", newline="") as f:
        a, b = csv.DictReader(f)
    assert (a["game"], a["bounced"], b["game"], b["bounced"], b["course_x_m"]) == ("a", "False", "b", "True", "")
    assert a["course_x_m"]
    assert list(read_json(out / "course.json")["pitchers"]) == ["self"]
    assert "a 1球、b 1球" in (out / "course.html").read_text(encoding="utf-8")


def test_設定や軌道が無ければ終了コード2(ws, tmp_path):  # noqa: F811
    w, video = ws
    assert sheet_main(["--out", str(w.root), "--video", str(video)]) == 2
    _with_marks(w)
    assert main(["--out", str(w.root)]) == 2
    assert main(["--out", str(tmp_path / "none")]) == 2


def test_動画の無い球は飛ばして次の球から画面の大きさを読む(tmp_path, video_factory):
    w = Workspace(tmp_path / "game")
    for name in ("pitch-0001", "pitch-0002"):
        (w.pitches / name).mkdir(parents=True)
    with pytest.raises(TruthError, match="大きさが分かりません"):
        frame_size(w)
    shutil.copy(video_factory([np.zeros((120, 160, 3), np.uint8)] * 3), w.pitches / "pitch-0002" / "clip.mp4")
    assert frame_size(w) == (160, 120)
