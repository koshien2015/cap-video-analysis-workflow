import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import numpy as np
import pytest

from cap_game_analysis.catch import CATCH_FILE
from cap_game_analysis.config import ConfigError, load_config, parse_config
from cap_game_analysis.dashboard import _typical_poses, build_data, main, stats_source
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.posetrack import PoseSample, PoseTrack, to_pose_json
from cap_game_analysis.relations import relate_ball, thirds
from cap_game_analysis.store import build_database
from cap_game_analysis.trajectory import estimate, fit
from cap_game_analysis.workspace import read_json, write_json
from helpers import person
from test_course import CAMERA, MARKS, SIZE
from test_keyframes import RELEASE
from test_pitcher_report import _game

SAMPLE = Path(__file__).parent.parent / "app" / "shared" / "samples" / "dashboard.json"
SELF = [{"name": "山田", "from_pitch": "pitch-0001", "person": "yamada", "team": "own"}]


def test_チームは自チームか相手だけを受け付ける(tmp_path):
    span = {"name": "a", "from_pitch": "pitch-0001"}
    assert parse_config({"pitchers": [{**span, "team": "opponent"}]}).pitchers[0].team == "opponent"
    assert parse_config({"pitchers": [span]}).pitchers[0].team == ""
    for bad in ("敵", 1, None):
        with pytest.raises(ConfigError):
            parse_config({"pitchers": [{**span, "team": bad}]})
    path = tmp_path / "config.json"
    write_json(path, {"pitchers": [{**span, "team": "own"}]})
    assert load_config(path, {"runtime": {"device": "cuda"}}).pitchers[0].team == "own"


def _flight(fps, last=0.5):
    """左右と高さが時間の2次式で動く球を、画面上の位置にする。"""
    points, release = {}, 100
    for k in range(1, round(last * fps) + 1):
        t = k / fps
        x, z = 0.2 - 0.3 * t - 0.4 * t * t, 1.3 + 0.5 * t - 2.0 * t * t
        px = CAMERA.project(np.array([x, -(1 - t / 0.5) * (MARKS.distance_m - 1), z]))[0]
        points[release + k] = (float(px[0]), float(px[1]))
    return points, release


@pytest.mark.parametrize("fps", [30, 60])
def test_軌道を元の放物線に戻す(fps):
    points, release = _flight(fps)
    curve = fit(estimate(points, release, fps, CAMERA, MARKS, None))
    assert curve[-1][0] == pytest.approx(0.5, abs=0.02)
    for t, x, z in curve:
        assert x == pytest.approx(0.2 - 0.3 * t - 0.4 * t * t, abs=0.01)
        assert z == pytest.approx(1.3 + 0.5 * t - 2.0 * t * t, abs=0.01)


def test_床に着いた後と少なすぎる点では軌道を描かない():
    points, release = _flight(30)
    spots = estimate(points, release, 30, CAMERA, MARKS, release + 8)
    assert [s.bounced for s in spots] == [False] * 7 + [True] * 8
    assert fit(spots)[-1][0] == pytest.approx(7 / 30, abs=0.01)
    assert fit(estimate(points, release, 30, CAMERA, MARKS, release + 7)) is None
    late = {release + 40: (1.0, 1.0)}
    assert estimate(late, release, 30, CAMERA, MARKS, None) == []


def _sample(count=40, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=count)
    return x, (x + rng.normal(size=count) * 0.3 > 0).astype(float), np.repeat(["g1", "g2"], count // 2)


def _verdict(metric, ball, games, error=0.01):
    return relate_ball({"a": metric}, ball, games, games, {"a": error})[0]


def test_ボールとの関係を3通りに判定する():
    x, ball, games = _sample()
    found = _verdict(x, ball, games)
    assert found["verdict"] == "related" and found["r"] > 0.5 and set(found["games"]) == {"g1", "g2"}
    assert _verdict(np.random.default_rng(5).normal(size=40), ball, games)["verdict"] == "unclear"
    assert _verdict(x, ball, games, error=99)["verdict"] == "unclear"
    assert _verdict(x, ball, games, error=None)["verdict"] == "unclear"
    assert _verdict(x[:19], ball[:19], games[:19])["verdict"] == "few"
    lopsided = np.zeros(40)
    lopsided[:4] = 1
    assert _verdict(x, lopsided, games)["verdict"] == "few"
    unknown = np.where(np.arange(40) < 22, np.nan, ball)
    assert _verdict(x, unknown, games)["verdict"] == "few"
    assert relate_ball({"a": np.array([])}, np.array([]), np.array([]), np.array([]), {})[0]["verdict"] == "few"


def test_結果が分からない球は誤差と比べるばらつきに入れない():
    x, ball, games = _sample()
    spread = _verdict(x, ball, games)["spread"]
    more = _verdict(np.append(x, [99.0, -99.0]), np.append(ball, [np.nan] * 2), np.append(games, ["g1", "g2"]))
    assert more["spread"] == pytest.approx(spread)


def test_値の小さい順に試合の中で3つに分ける():
    values = np.array([1, 2, 3, 101, 102, 103, np.nan])
    ball = np.array([0, 1, 1, 0, 0, 1, 1.0])
    assert thirds(values, ball, np.array(["a"] * 3 + ["b"] * 3 + ["a"])) == [[0, 2], [1, 2], [2, 2]]


def _marked(root, name, pitchers=SELF, count=6):
    ws = _game(root, name, pitchers, count)
    config = read_json(ws.root / "config.json")
    write_json(ws.root / "config.json", {**config, "marks": {"rubber": MARKS.rubber, "plate": MARKS.plate}})
    batter = PoseTrack("batter", tuple(PoseSample(i, i / 30, 2, person(dx=1300, dy=350)) for i in range(70)))
    for p in range(1, count + 1):
        write_json(ws.pitch_dir(f"pitch-{p:04d}") / "batter.pose.json", to_pose_json(batter, f"pitch-{p:04d}", 30, "v", {}))
    write_json(ws.reports / "cap-sheets" / "index.json", {"width": SIZE[0], "height": SIZE[1], "fps": 30, "pitches": {}})
    return ws


def _points(ws, pid="pitch-0002", bounce=99):
    points, release = _flight(30)
    lines = [f"{pid},{f - release + RELEASE},{x},{y},{int(f - release >= bounce)}" for f, (x, y) in points.items()]
    (ws.reports / "cap-points.csv").write_text("\n".join(["pitch_id,frame_index,x,y,bounced", *lines]), encoding="utf-8")


def _build(root):
    build_database(root / "games", root / "cap.sqlite")
    return build_data(root / "cap.sqlite", root / "games")


def test_コースと軌道とフォームを1球ずつまとめる(tmp_path):
    ws = _marked(tmp_path, "g1")
    _points(ws)
    data = _build(tmp_path)
    assert [p["id"] for p in data["pitches"]] == [f"pitch-{i:04d}" for i in range(2, 7)]  # 投球練習は除く
    first, second = data["pitches"][:2]
    assert first["course"] == pytest.approx([-0.05, 1.05], abs=0.02)
    assert len(first["curve"]) >= 14 and first["side"] == "右打者"
    assert second["course"] is None and second["curve"] is None and second["bounced"] is False
    assert second["form"]["head_travel"] is not None  # 位置を読む前でもフォームは出す
    assert data["pitchers"][0]["team"] == "own"
    status = data["games"][0]["status"]
    assert (status["pitches"], status["course"], status["results"], status["marks"]) == (5, 1, 5, True)
    skeleton = data["skeletons"][first["key"]]
    assert skeleton["frames"][0][0] >= -1.0 and skeleton["frames"][-1][0] <= 0.6 and len(skeleton["frames"][0][1]) == 17


@pytest.mark.parametrize("outcome, timed", [("called_strike", True), ("foul", False)])
def test_捕球までの時間が分かる球だけ球ごとの速さで軌道を出す(tmp_path, outcome, timed):
    ws = _marked(tmp_path, "g1", count=3)
    _points(ws)
    (ws.reports / "pitch-results.csv").write_text(f"pitch_id,outcome,pitch_type,memo\npitch-0002,{outcome},,", encoding="utf-8")
    write_json(ws.reports / CATCH_FILE, {"version": "x", "frames": {"pitch-0002": RELEASE + 18}})
    pitches = {p["id"]: p for p in _build(tmp_path)["pitches"]}
    flight = pitches["pitch-0002"]["flight"]
    assert flight["timed"] is timed
    assert flight["arrival"] == (pytest.approx(0.523, abs=0.002) if timed else 0.5)
    assert flight["release"][1] == pytest.approx(1 - MARKS.distance_m) and len(flight["release"]) == 3
    assert len(flight["path"][0]) == 4 and pitches["pitch-0003"]["flight"] is None


def test_打席とカウントを投球に付ける(tmp_path):
    ws = _game(tmp_path, "g1", SELF, 5)
    outcomes = ["no_batter", "ball", "in_play_hit", "called_strike", "ball"]
    lines = [f"pitch-{i:04d},{o},0," for i, o in enumerate(outcomes, 1)]
    (ws.reports / "pitch-results.csv").write_text("\n".join(["pitch_id,outcome,pitch_type,memo", *lines]), encoding="utf-8")
    data = _build(tmp_path)
    assert [(p["atBat"], p["atBatPitch"], p["count"]) for p in data["pitches"]] == [
        ("g1/1", 1, [0, 0]), ("g1/1", 2, [1, 0]), ("g1/2", 1, [0, 0]), ("g1/2", 2, [0, 1])]
    assert [(a["key"], a["status"], a["batter"]) for a in data["atBats"]] == [("g1/1", "仮", None), ("g1/2", "仮", None)]


def test_姿勢の中央値は試合と投手と球種ごとに作る():
    def shape(x):
        return {"frames": [[0.0, [[x, 10], None]], [0.033, [[x, 20], [x, 1]]]]}
    pitches = [{"key": str(i), "game": g, "pitcher": "a", "type": t} for i, (g, t) in enumerate([("g1", "カーブ")] * 3 + [("g2", "カーブ")])]
    skeletons = {"0": shape(1), "1": shape(2), "2": {"frames": shape(9)["frames"][:1]}, "3": shape(50)}
    first, second = _typical_poses(pitches, skeletons)
    assert (first["game"], first["count"], second["game"], second["count"]) == ("g1", 3, "g2", 1)
    assert first["frames"] == [[0.0, [[2, 10], None]], [0.033, [[2, 20], [2, 1]]]]  # 9 は後ろのコマが無い
    assert _typical_poses(pitches, {}) == []


def _short(data):
    """見本は読める大きさにする。骨格は2コマだけ残す。"""
    cut = {k: {**v, "frames": v["frames"][:2]} for k, v in data["skeletons"].items()}
    return {**data, "skeletons": cut, "poses": [{**p, "frames": p["frames"][:2]} for p in data["poses"]]}


def _near(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_near(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_near, a, b))
    if isinstance(a, float) and isinstance(b, (int, float)) and not isinstance(b, bool):
        return a == pytest.approx(b, abs=2e-3)
    return a == b and isinstance(a, bool) == isinstance(b, bool)


def test_アプリと取り決めた見本と同じ形で出す(tmp_path):
    ws = _marked(tmp_path, "g1", count=3)
    _points(ws)
    (ws.reports / "pitch-speeds.csv").write_text("pitch_id,kmh\npitch-0002,78\n", encoding="utf-8")
    write_json(ws.reports / CATCH_FILE, {"version": "x", "frames": {"pitch-0002": RELEASE + 18}})
    _game(tmp_path, "g2", [{"name": "相手", "from_pitch": "pitch-0001", "team": "opponent"}], 3)
    data = json.loads(json.dumps(_short(_build(tmp_path)), ensure_ascii=False))
    if os.environ.get("UPDATE_SAMPLES"):
        write_json(SAMPLE, data, indent=None)
    assert _near(data, read_json(SAMPLE))
    assert [(p["speed"], p["meanSpeed"]) for p in data["pitches"] if p["speed"]] == [(78, pytest.approx(55.3, abs=0.1))]


def test_床に着いてからベースに届いた球はコースを出さない(tmp_path):
    _points(_marked(tmp_path, "g1"), bounce=10)
    first = _build(tmp_path)["pitches"][0]
    assert first["course"] is None and first["bounced"] is True and first["curve"]


def test_印も結果も無い試合も止まらず状況を出す(tmp_path):
    ws = _game(tmp_path, "g1", [{"name": "相手", "from_pitch": "pitch-0001"}], 4)
    (ws.reports / "pitch-results.csv").unlink()
    data = _build(tmp_path)
    status = data["games"][0]["status"]
    assert (status["pitches"], status["results"], status["typed"], status["course"], status["marks"]) == (4, 0, 0, 0, False)
    assert data["pitches"][0]["outcome"] == "" and data["pitches"][0]["ball"] is None
    assert data["pitches"][0]["flight"] is None
    assert {r["verdict"] for r in data["pitchers"][0]["relations"]} == {"few"}


def test_同じ人のチームが食い違えば知らせる(tmp_path):
    _game(tmp_path, "g1", SELF, 3)
    _game(tmp_path, "g2", [{**SELF[0], "team": "opponent"}], 3)
    with pytest.raises(TruthError, match="g2"):
        build_database(tmp_path / "games", tmp_path / "cap.sqlite")


def test_片方の試合だけに書いたチームも使う(tmp_path):
    _game(tmp_path, "g1", [{k: v for k, v in SELF[0].items() if k != "team"}], 3)
    _game(tmp_path, "g2", SELF, 3)
    assert _build(tmp_path)["pitchers"][0]["team"] == "own"


def test_1回の実行で画面を作り名前に記号があっても壊れない(tmp_path, capsys):
    _game(tmp_path, "g1", [{"name": "</script><b>x", "from_pitch": "pitch-0001"}], 3)
    assert main(["--workspace", str(tmp_path)]) == 0
    out = tmp_path / "dashboard"
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "</script><b>x" not in page and "__DATA__" not in page and "__STATS__" not in page
    embedded = json.loads(page.split('id="data">')[1].split("</script>")[0])
    assert embedded == read_json(out / "dashboard.json") and embedded["version"].startswith("dashboard/")
    assert main(["--workspace", str(tmp_path / "none")]) == 2


def test_計算した値はSQLiteにも入る(tmp_path):
    _points(_marked(tmp_path, "g1"))
    _build(tmp_path)
    db = sqlite3.connect(tmp_path / "cap.sqlite")
    assert db.execute("SELECT count(*) FROM courses WHERE x IS NOT NULL").fetchone() == (1,)
    assert db.execute("SELECT count(*) FROM trajectory").fetchone()[0] == 15
    assert db.execute("SELECT count(*) FROM metrics WHERE metric = 'delivery_head_travel'").fetchone()[0] == 5  # 投球練習は測らない
    db.close()


def _node(expression, value):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node が無い")
    script = f"const S = new Function({json.dumps(stats_source())} + '; return Stats;')(); const v = {json.dumps(value)};" \
             f"console.log(JSON.stringify({expression}))"
    return json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, encoding="utf-8").stdout)


def _pitch(**kwargs):
    base = {"pitcher": "a", "game": "g", "type": "", "side": "右打者", "inZone": None, "swung": None, "whiff": False, "ball": None,
            "inPlay": False, "hit": False}
    return {**base, **kwargs}


def test_画面の集計は分からない球を分母に入れない():
    pitches = [_pitch(inZone=True, swung=True, whiff=True, ball=False), _pitch(inZone=False, swung=False, ball=True),
               _pitch(swung=True, ball=False, inPlay=True, hit=True), _pitch()]
    assert _node("S.summarize(v)", pitches) == {"count": 4, "zone": [1, 2], "whiff": [1, 2], "ball": [1, 3], "hit": [1, 1]}
    assert _node("S.summarize(v)", []) == {"count": 0, "zone": [0, 0], "whiff": [0, 0], "ball": [0, 0], "hit": [0, 0]}


def test_球速は測った球だけで平均し何球で測ったかを出す():
    assert _node("S.speeds(v)", [_pitch(speed=70), _pitch(speed=80), _pitch(speed=None)]) == {"of": [2, 3], "mean": 75, "max": 80}
    assert _node("S.speeds(v)", [_pitch(speed=None)]) == {"of": [0, 1], "mean": None, "max": None}


def test_スピードガンの初速と映像の平均は別々に集計する():
    pitches = [_pitch(speed=80, meanSpeed=None), _pitch(speed=None, meanSpeed=50), _pitch(speed=90, meanSpeed=60)]
    assert _node("S.speeds(v)", pitches)["mean"] == 85
    assert _node("S.speeds(v, 'meanSpeed')", pitches) == {"of": [2, 3], "mean": 55, "max": 60}


def test_画面の絞り込みと範囲と中央の軌道():
    pitches = [_pitch(type="カーブ"), _pitch(side="左打者"), _pitch(pitcher="b")]
    count = "S.filterPitches(v, {}).length + 10 * S.filterPitches(v, {pitcher: 'a'}).length + 100 * S.filterPitches(v, {pitcher: 'a', side: '左打者'}).length"
    assert _node(count, pitches) == 123
    assert _node("S.filterPitches(v, {type: '球種未入力'}).length", pitches) == 2
    assert _node("S.wilson(6, 28)", None) == pytest.approx([0.102, 0.395], abs=0.002)
    assert _node("S.wilson(0, 0)", None) is None
    curves = [[[0.1, 0, 1], [0.2, 0, 2]], [[0.1, 2, 3], [0.2, 2, 4]], [[0.1, 4, 9]]]
    assert _node("S.medianCurve(v)", curves) == [[0.1, 2, 3]]
    assert _node("S.medianCurve([])", None) == []
