import io
import json
import os
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from cap_game_analysis import cli
from cap_game_analysis.camera import Camera
from cap_game_analysis.config import ConfigError, load_config
from cap_game_analysis.engine import main
from cap_game_analysis.evaluate import TruthError
from cap_game_analysis.game_setup import frame_jpeg, list_videos, register, relocate, save_settings, settings
from cap_game_analysis.inputs import load_video, save_video
from cap_game_analysis.matches import Match, load_matches
from cap_game_analysis.video import VideoError
from cap_game_analysis.workspace import Workspace, read_json, write_json
from conftest import stamped, write_turned, write_video
from test_course import CORNERS, MARKS
from test_pipeline import FakeBackend, frames

SAMPLES = Path(__file__).parent.parent / "app" / "shared" / "samples"
ACTIVITY = {"smooth_sec": 0.1, "pre_sec": 0.3, "post_sec": 0.3, "long_edge": 320}
PLACES = {"activityRoi": [0.1, 0.3, 0.8, 0.5], "pitcherRoi": [0.0, 0.5, 0.5, 0.5], "batterRoi": [0.5, 0.0, 0.5, 0.45]}


def _video(folder, name="a.mkv", base=60):
    folder.mkdir(exist_ok=True)
    return write_video(folder / name, [stamped(i, base=base) for i in range(30)])


def _save(root, game="g1", check=False, **patch):
    now = settings(root, game)
    return save_settings(root, game, json.loads(json.dumps({**now["values"], **patch})), now["revision"], check)


@pytest.fixture
def analyzed(tmp_path, monkeypatch):
    """登録して、範囲を決めて、解析まで済ませた試合。"""
    folder = tmp_path / "動画"
    folder.mkdir()
    video = write_video(folder / "試合.mkv", frames())
    register(tmp_path, "g1", video)
    ws = Workspace(tmp_path / "games" / "g1")
    write_json(ws.root / "config.json", {**read_json(ws.root / "config.json"), "activity": ACTIVITY})
    assert _save(tmp_path, **PLACES) == []
    monkeypatch.setattr(cli, "build_backend", lambda *_: FakeBackend())
    assert cli.main(["--video", str(video), "--game-id", "g1", "--config", str(ws.root / "config.json"), "--out", str(ws.root)]) == 0
    return SimpleNamespace(root=tmp_path, ws=ws, video=video)


def test_動画を登録すると一覧に試合の名前が付く(tmp_path):
    video = _video(tmp_path / "動画")
    (tmp_path / "動画" / "メモ.txt").write_text("x", encoding="utf-8")
    assert [(v["name"], v["game"]) for v in list_videos(tmp_path, tmp_path / "動画")] == [("a.mkv", None)]
    register(tmp_path, "東大戦 2回裏", video, "2026-03-20", "体育館")
    assert [v["game"] for v in list_videos(tmp_path, tmp_path / "動画")] == ["東大戦 2回裏"]
    found = settings(tmp_path, "東大戦 2回裏")
    assert found["analyzed"] is False
    assert load_matches(tmp_path) == [Match("東大戦 2回裏", "2026-03-20", "体育館", ("東大戦 2回裏",))]
    assert found["video"] == {"path": str(video), "name": "a.mkv", "found": True, "width": 320, "height": 240,
                              "durationSec": pytest.approx(29 / 30, abs=0.01)}


@pytest.mark.parametrize("name", ["", "..", "a/b", "a\\b", "C:x", "nul", "con.txt", " a", "a.", "-x", "a%2F", "あ" * 61])
def test_フォルダに使えない名前は断り何も残さない(tmp_path, name):
    with pytest.raises(ConfigError):
        register(tmp_path, name, _video(tmp_path / "動画"))
    assert not (tmp_path / "games").exists()


def test_同じ動画と同じ名前と動画でないものを断る(tmp_path):
    video = _video(tmp_path / "動画")
    register(tmp_path, "g1", video)
    with pytest.raises(ConfigError, match="g1 として登録済み"):
        register(tmp_path, "g2", video)
    other = _video(tmp_path / "動画", "b.mkv", base=90)
    with pytest.raises(ConfigError, match="同じ名前"):
        register(tmp_path, "G1", other)
    broken = tmp_path / "動画" / "c.mp4"
    broken.write_bytes(b"x")
    for path in (broken, tmp_path / "無い.mp4", Path("a.mkv")):
        with pytest.raises(VideoError):
            register(tmp_path, "g3", path)
    assert [d.name for d in (tmp_path / "games").iterdir()] == ["g1"]


def test_同じ会場の試合から位置だけを写す(tmp_path):
    register(tmp_path, "g1", _video(tmp_path / "動画"), "2026-03-20", "体育館")
    _save(tmp_path, **PLACES, rubber=MARKS.rubber, plate=MARKS.plate,
          pitchers=[{"name": "山田", "fromPitch": "pitch-0001", "person": "yamada", "team": "own"}])
    register(tmp_path, "g2", _video(tmp_path / "動画", "b.mkv", base=90), copy_from="g1")
    values = settings(tmp_path, "g2")["values"]
    assert values["pitcherRoi"] == (0.0, 0.5, 0.5, 0.5) and len(values["rubber"]) == 2
    assert values["pitchers"] == []
    assert settings(tmp_path, "g2")["people"] == [{"person": "yamada", "name": "山田"}]


def test_向きの違う映像からは位置を写さない(tmp_path):
    register(tmp_path, "g1", _video(tmp_path / "動画"))
    phone = write_turned(tmp_path / "動画" / "phone.mov", [stamped(i, 240, 320) for i in range(5)])
    with pytest.raises(ConfigError, match="新しく決める"):
        register(tmp_path, "g2", phone, copy_from="g1")
    assert not (tmp_path / "games" / "g2").exists()
    register(tmp_path, "g2", phone)
    video = settings(tmp_path, "g2")["video"]
    assert (video["width"], video["height"]) == (240, 320)
    image = cv2.imdecode(np.frombuffer(frame_jpeg(tmp_path, "g2", 0), np.uint8), cv2.IMREAD_COLOR)
    assert image.shape == (320, 240, 3)


def test_縦横を逆に登録してある前の版の試合でも正しい大きさで位置を決める(tmp_path):
    phone = write_turned(tmp_path / "phone.mov", [stamped(i, 240, 320) for i in range(5)])
    register(tmp_path, "g1", phone)
    ws = Workspace(tmp_path / "games" / "g1")
    save_video(ws, replace(load_video(ws), width=320, height=240))
    video = settings(tmp_path, "g1")["video"]
    assert (video["width"], video["height"]) == (240, 320)
    true = Camera(300, (0.5, -14.5, 1.6), (-0.05, 0.1, 0.0), (240, 320))
    seen = (true.project(CORNERS) / (240, 320)).round(4).tolist()
    _save(tmp_path, rubber=seen[:2], plate=seen[2:])  # 逆の大きさで計算すると、カメラが決まらない
    with pytest.raises(ConfigError, match="新しく決める"):
        register(tmp_path, "g2", _video(tmp_path / "動画"), copy_from="g1")
    phone.unlink()
    assert settings(tmp_path, "g1")["video"]["found"] is False


def test_ある試合に映像を足すと日付と会場を入れ直さずに済む(tmp_path):
    folder = tmp_path / "動画"
    assert register(tmp_path, "開幕戦", _video(folder), "2026-03-20", "体育館") == "開幕戦"
    assert register(tmp_path, "開幕戦", _video(folder, "b.mkv", base=90), copy_from="開幕戦", add=True) == "開幕戦-2"
    assert load_matches(tmp_path) == [Match("開幕戦", "2026-03-20", "体育館", ("開幕戦", "開幕戦-2"))]
    third = _video(folder, "c.mkv", base=120)
    with pytest.raises(ConfigError, match="試合がありません"):
        register(tmp_path, "決勝", third, add=True)
    with pytest.raises(ConfigError, match="日付"):
        register(tmp_path, "決勝", third, "昨日")
    assert len(list((tmp_path / "games").iterdir())) == 2


def test_動画を動かしたら同じ動画だけを選び直せる(tmp_path):
    video = _video(tmp_path / "動画")
    register(tmp_path, "g1", video)
    other = _video(tmp_path / "動画", "b.mkv", base=90)
    moved = video.rename(tmp_path / "動いた.mkv")
    assert settings(tmp_path, "g1")["video"]["found"] is False
    with pytest.raises(VideoError, match="見つかりません"):
        frame_jpeg(tmp_path, "g1", 0)
    with pytest.raises(VideoError, match="中身が違います"):
        relocate(tmp_path, "g1", other)
    relocate(tmp_path, "g1", moved)
    assert settings(tmp_path, "g1")["video"]["found"] is True


def test_時刻の画像を取り出し範囲の外は端にする(tmp_path):
    register(tmp_path, "g1", _video(tmp_path / "動画"))
    for sec in (0, 0.2, 99, -1):
        image = cv2.imdecode(np.frombuffer(frame_jpeg(tmp_path, "g1", sec), np.uint8), cv2.IMREAD_COLOR)
        assert image.shape == (240, 320, 3)


def test_設定を書いても手で書いたほかの項目は残し前の内容を控える(tmp_path):
    register(tmp_path, "g1", _video(tmp_path / "動画"))
    path = tmp_path / "games" / "g1" / "config.json"
    write_json(path, {**read_json(path), "verify": {"min_ankle_lift": 0.7}, "roles": {"min_box_height": 0.05}})
    before = path.read_bytes()
    _save(tmp_path, **PLACES)
    config = load_config(path)
    assert (config.verify.min_ankle_lift, config.roles.min_box_height) == (0.7, 0.05)
    assert path.with_name("config.previous.json").read_bytes() == before
    _save(tmp_path, activityRoi=None, pitcherRoi=None)
    assert load_config(path).activity_roi is None and load_config(path).roles.pitcher_roi is None


@pytest.mark.parametrize("patch, reason", [
    ({"pitcherRoi": [0.5, 0.5, 0.9, 0.2]}, "はみ出さない"),
    ({"rubber": MARKS.rubber}, "両方"),
    ({"rubber": [[0.1, 0.1], [0.9, 0.9]], "plate": [[0.2, 0.1], [0.3, 0.9]]}, "カメラの位置"),
    ({"pitchers": [{"name": " ", "fromPitch": "pitch-0001", "person": "", "team": ""}]}, "名前"),
    ({"pitchers": [{"name": n, "fromPitch": "pitch-0001", "person": "", "team": ""} for n in "ab"]}, "2人"),
])
def test_おかしな設定は書かずに理由を返す(tmp_path, patch, reason):
    register(tmp_path, "g1", _video(tmp_path / "動画"))
    path = tmp_path / "games" / "g1" / "config.json"
    before = path.read_bytes()
    with pytest.raises(ConfigError, match=reason):
        _save(tmp_path, **patch)
    assert path.read_bytes() == before


def test_先に変わっていた設定は上書きしない(tmp_path):
    register(tmp_path, "g1", _video(tmp_path / "動画"))
    now = settings(tmp_path, "g1")
    _save(tmp_path, **PLACES)
    with pytest.raises(ConfigError, match="先に変わって"):
        save_settings(tmp_path, "g1", now["values"], now["revision"], False)


def test_解析した後の変更は影響を先に知らせる(analyzed):
    before = (analyzed.ws.root / "config.json").read_bytes()
    assert _save(analyzed.root, check=True) == []
    assert "姿勢の推定から" in _save(analyzed.root, check=True, pitcherRoi=[0.0, 0.4, 0.5, 0.6])[0]
    assert "最初から" in _save(analyzed.root, check=True, activityRoi=None)[0]
    assert "重なって" in _save(analyzed.root, check=True, batterRoi=[0.4, 0.4, 0.5, 0.5])[-1]
    assert (analyzed.ws.root / "config.json").read_bytes() == before
    with pytest.raises(ConfigError, match="pitch-0099"):
        _save(analyzed.root, pitchers=[{"name": "a", "fromPitch": "pitch-0099", "person": "", "team": ""}])


def test_入力のある試合では投球の番号がずれる変更を断る(analyzed):
    (analyzed.ws.reports / "pitch-results.csv").write_text("pitch_id,outcome,pitch_type,memo\npitch-0001,ball,,\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="番号がずれ"):
        _save(analyzed.root, activityRoi=None)
    _save(analyzed.root, pitcherRoi=[0.0, 0.4, 0.5, 0.6], pitchers=[{"name": "a", "fromPitch": "pitch-0001", "person": "", "team": ""}])
    assert settings(analyzed.root, "g1")["values"]["pitchers"][0]["name"] == "a"


def test_捕球の直しだけの試合でも投球の番号がずれる変更を断る(analyzed):
    (analyzed.ws.reports / "catch-fixes.csv").write_text("pitch_id,catch_frame\npitch-0001,\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="番号がずれ"):
        _save(analyzed.root, activityRoi=None)


def test_コマンドで解析した試合も動画の場所が分かる(analyzed):
    from contextlib import closing
    import sqlite3

    with closing(sqlite3.connect(analyzed.root / "inputs.sqlite")) as db, db:
        db.execute("DELETE FROM videos")
    found = load_video(analyzed.ws)
    assert (Path(found.path), found.width, found.duration_sec) == (analyzed.video, 320, pytest.approx(5.0, abs=0.05))


def test_無い試合の設定は断る(tmp_path):
    for name in ("g9", "..", ""):
        with pytest.raises(TruthError, match="試合がありません"):
            settings(tmp_path, name)


def test_登録した動画を解析し残りの工程が分かる(analyzed, capsys):
    assert settings(analyzed.root, "g1")["remaining"] == []
    _save(analyzed.root, pitcherRoi=[0.0, 0.4, 0.5, 0.6])
    assert settings(analyzed.root, "g1")["remaining"] == ["pose", "verify", "render"]
    assert main(["analyze", "--game", "g1", "--workspace", str(analyzed.root)]) == 0
    ticks = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert ticks[-1] == {"stage": "render", "done": 1, "total": 1}
    assert settings(analyzed.root, "g1")["remaining"] == []


def test_位置が決まっていれば解析に続けて軌道も求める(analyzed, capsys):
    root = ["--game", "g1", "--workspace", str(analyzed.root), "--model", str(analyzed.root / "none.onnx")]

    def remaining():
        assert main(["settings", *root]) == 0
        return json.loads(capsys.readouterr().out)["remaining"]

    def stages():
        assert main(["analyze", *root]) == 0
        return [json.loads(line)["stage"] for line in capsys.readouterr().out.splitlines()]

    assert (remaining(), stages()) == ([], [])
    _save(analyzed.root, rubber=MARKS.rubber, plate=MARKS.plate)
    assert remaining() == ["cap"]
    assert set(stages()) == {"cap"}  # 姿勢はやり直さない
    assert (analyzed.ws.reports / "cap-frames" / "index.json").is_file()
    assert (remaining(), stages()) == ([], [])
    _save(analyzed.root, pitcherRoi=[0.0, 0.4, 0.5, 0.6])
    assert remaining() == ["pose", "verify", "render", "cap"]
    assert list(dict.fromkeys(stages())) == ["pose", "render", "cap"]


def test_解析できない試合は始める前に理由を返す(analyzed, capsys):
    def refused():
        assert main(["analyze", "--game", "g1", "--workspace", str(analyzed.root)]) == 2
        return capsys.readouterr().err

    path = analyzed.ws.root / "config.json"
    good = read_json(path)
    write_json(path, {**good, "roles": {}})
    assert "範囲を決めて" in refused()
    (analyzed.ws.reports / "pitch-results.csv").write_text("pitch_id,outcome,pitch_type,memo\npitch-0001,ball,,\n", encoding="utf-8")
    write_json(path, {**good, "activity_roi": None})
    assert "番号がずれ" in refused()
    write_json(path, good)
    analyzed.video.write_bytes(b"x")
    assert "中身が" in refused()
    analyzed.video.unlink()
    assert "見つかりません" in refused()


@pytest.mark.parametrize("tool, providers, device", [("x", ["CUDAExecutionProvider"], "cuda:0"), (None, ["CUDAExecutionProvider"], "cpu"),
                                                     ("x", ["CPUExecutionProvider"], "cpu")])
def test_GPUが使えるPCではGPUで解析する設定にする(tmp_path, monkeypatch, tool, providers, device):
    import onnxruntime

    video = _video(tmp_path / "動画")
    which = shutil.which
    monkeypatch.setattr("shutil.which", lambda name: tool if name == "nvidia-smi" else which(name))
    monkeypatch.setattr(onnxruntime, "get_available_providers", lambda: providers)
    register(tmp_path, "g1", video)
    assert load_config(tmp_path / "games" / "g1" / "config.json").runtime.device == device


def _run(capsys, monkeypatch, *args, stdin=None):
    if stdin is not None:
        monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(stdin, ensure_ascii=False).encode())))
    assert main(list(args)) == 0
    return json.loads(capsys.readouterr().out)


def test_アプリと取り決めた見本と同じ形で出す(tmp_path, capsys, monkeypatch):
    video, root = _video(tmp_path / "動画"), ["--workspace", str(tmp_path)]
    os.utime(video, (1_700_000_000, 1_700_000_000))
    _run(capsys, monkeypatch, "register", "--match", "g1", "--video", str(video), "--venue", "体育館", *root)
    revision = settings(tmp_path, "g1")["revision"]
    values = {**settings(tmp_path, "g1")["values"], **PLACES, "rubber": MARKS.rubber, "plate": MARKS.plate,
              "pitchers": [{"name": "山田", "fromPitch": "pitch-0001", "person": "yamada", "team": "own"}]}
    saved = _run(capsys, monkeypatch, "save-settings", "--game", "g1", "--revision", revision, *root, stdin=values)
    listed = _run(capsys, monkeypatch, "videos", "--folder", str(video.parent), *root)
    # 場所、大きさ、設定の版は PC によって変わる
    saved["video"]["path"] = listed["videos"][0]["path"] = "C:\\動画\\a.mkv"
    saved["revision"], listed["videos"][0]["bytes"] = "0123456789abcdef", 1000
    for name, found in (("settings.json", saved), ("videos.json", listed)):
        if os.environ.get("UPDATE_SAMPLES"):
            (SAMPLES / name).write_text(json.dumps(found, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        assert found == read_json(SAMPLES / name)
