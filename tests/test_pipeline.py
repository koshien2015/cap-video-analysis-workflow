"""偽の推論器で detect → pose → render を通す。フレーム番号が工程の間でずれないことも確かめる。"""

import csv
import json

import cv2
import numpy as np
import pytest

from cap_game_analysis import cli
from cap_game_analysis.config import GameConfig
from cap_game_analysis.preview import write_preview
from cap_game_analysis.video import probe
from conftest import stamped, write_turned
from helpers import person, read_image

MOVING = range(50, 80)


class FakeBackend:
    def __init__(self):
        self.seen = []

    def describe(self):
        return {"name": "fake"}

    def infer(self, frame, select=None):
        index = int(frame[0, 0, 0])
        self.seen.append(index)
        self.selected = select
        # 投手は 62〜75 フレームで、肩の高さの手首を打者の方向へ速く振る。打者は動かない
        wrist = (122 + 40 * (index - 62), 60) if 62 <= index <= 75 else (122, 110)
        lift = 90 if 55 <= index <= 65 else 0
        people = [person(wrist=wrist, ankle_lift=lift), person(dx=150, dy=-90), person(dx=100, dy=-150)]
        return [p for p in people if select is None or select(p.box)]


def frames():
    result = []
    for i in range(150):
        f = stamped(i)
        if i in MOVING:
            x = 60 + (i % 8) * 15
            f[100:160, x:x + 30] = 250
        result.append(f)
    return result


@pytest.fixture
def game(tmp_path, video_factory, monkeypatch):
    video = video_factory(frames())
    config = tmp_path / "config.json"
    config.write_text(json.dumps({
        "activity_roi": [0.1, 0.3, 0.8, 0.5],
        "activity": {"smooth_sec": 0.1, "pre_sec": 0.3, "post_sec": 0.3, "long_edge": 320},
        "roles": {"pitcher_roi": [0.0, 0.5, 0.5, 0.5], "batter_roi": [0.5, 0.0, 0.5, 0.55]},
    }), encoding="utf-8")
    backend = FakeBackend()
    calls = []

    def build(models, runtime):
        calls.append(1)
        return backend

    monkeypatch.setattr(cli, "build_backend", build)
    out = tmp_path / "ws"
    args = ["--video", str(video), "--game-id", "g1", "--config", str(config), "--out", str(out)]
    return {"args": args, "out": out, "backend": backend, "calls": calls}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_動画から投球区間と骨格と1球ごとの動画を作る(game):
    assert cli.main(game["args"]) == 0
    out = game["out"]
    events = read(out / "detection" / "pitch-events.json")["events"]
    assert len(events) == 1
    event = events[0]
    assert event["start_frame"] <= 50 < event["end_frame"]
    assert event["is_pitch"] is True
    assert event["evidence"]["release_frame_candidate"] == 75
    assert event["evidence"]["throwing_hand_estimate"] == "right"

    pitcher = read(out / "pitches" / "pitch-0001" / "pitcher.pose.json")
    batter = read(out / "pitches" / "pitch-0001" / "batter.pose.json")
    indices = [f["frame_index"] for f in pitcher["frames"]]
    # pose.json の番号 = 推論器が受け取ったフレームに書かれた番号 = 区間の番号
    assert indices == game["backend"].seen
    assert indices == list(range(event["start_frame"], event["end_frame"]))
    assert pitcher["meta"]["subject"] == "pitcher" and batter["meta"]["subject"] == "batter"
    assert batter["frames"][0]["box"][0] == 220

    sheet = read_image(out / "pitches" / "pitch-0001" / "sheet.jpg")
    assert sheet.shape[1] == 640 * 3
    path = out / "pitches" / "pitch-0001" / "clip.mp4"
    assert probe(path).frame_count == event["end_frame"] - event["start_frame"]
    # 骨格を描き込まない。投手の骨格のある所も、元の映像のまま
    video = cv2.VideoCapture(str(path))
    clip = [video.read()[1] for _ in indices]
    video.release()
    source = frames()
    for k in (0, 10, len(indices) - 1):
        assert np.abs(clip[k].astype(int) - source[indices[k]].astype(int)).mean() < 3
        assert np.ptp(clip[k][60:100].astype(int), axis=2).max() < 30  # 灰色の映像に、骨格の色が無い

    manifest = read(out / "manifest.json")
    assert [p["pitch_id"] for p in manifest["pitches"]] == ["pitch-0001"]
    assert manifest["pitches"][0]["scoresheet"] is None
    summary = read(out / "reports" / "summary.json")
    assert summary["pitches"] == 1 and summary["backend"] == {"name": "fake"}


def test_再実行では済んだ工程を飛ばし人が書いた正解の欄を残す(game):
    assert cli.main(game["args"]) == 0
    review = game["out"] / "reports" / "review.csv"
    rows = list(csv.DictReader(review.open(encoding="utf-8-sig")))
    rows[0]["truth_is_pitch"] = "1"
    with review.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    seen_before = len(game["backend"].seen)

    assert cli.main(game["args"]) == 0
    summary = read(game["out"] / "reports" / "summary.json")
    assert all(s["skipped"] for s in summary["stages"])
    assert len(game["backend"].seen) == seen_before
    again = list(csv.DictReader(review.open(encoding="utf-8-sig")))
    assert again[0]["truth_is_pitch"] == "1"


def test_途中で止まった区間だけやり直す(game):
    assert cli.main(game["args"] + ["--stage", "pose"]) == 0
    (game["out"] / "pitches" / "pitch-0001" / "pose.done.json").unlink()
    (game["out"] / "stages" / "pose.json").unlink()
    before = len(game["backend"].seen)
    assert cli.main(game["args"] + ["--stage", "pose"]) == 0
    assert len(game["backend"].seen) == before * 2


def test_動画も済んだ区間は作り直さず進み具合を出す(game, capsys):
    assert cli.main(game["args"] + ["--progress"]) == 0
    ticks = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [t["stage"] for t in ticks] == ["detect", "pose", "pose", "render", "render"]
    assert ticks[-1] == {"stage": "render", "done": 1, "total": 1}
    clip = game["out"] / "pitches" / "pitch-0001" / "clip.mp4"
    before = clip.stat().st_mtime_ns
    (game["out"] / "stages" / "render.json").unlink()
    assert cli.main(game["args"]) == 0
    assert clip.stat().st_mtime_ns == before
    assert capsys.readouterr().out == ""
    clip.unlink()
    old = clip.with_name("overlay.mp4")
    old.write_bytes(b"old")
    (game["out"] / "stages" / "render.json").unlink()
    assert cli.main(game["args"]) == 0
    assert clip.is_file() and not old.exists()  # 描き込んだ頃の動画は残さない
    assert not clip.with_name("clip.part.mp4").exists()


def test_設定の誤りは終了コード2(game, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"camera_view": "drone"}), encoding="utf-8")
    args = list(game["args"])
    args[args.index("--config") + 1] = str(bad)
    assert cli.main(args) == 2


def test_止まった時点で済んでいた区間は書き出されている(tmp_path, video_factory, monkeypatch):
    many = []
    for i in range(240):
        f = stamped(i)
        if 30 <= i < 60 or 150 <= i < 180:
            x = 60 + (i % 8) * 15
            f[100:160, x:x + 30] = 250
        many.append(f)
    video = video_factory(many, name="two.mkv")
    config = tmp_path / "c.json"
    config.write_text(json.dumps({
        "activity_roi": [0.1, 0.3, 0.8, 0.5],
        "activity": {"smooth_sec": 0.1, "pre_sec": 0.3, "post_sec": 0.3, "long_edge": 320},
        "roles": {"pitcher_roi": [0.0, 0.5, 0.5, 0.5], "batter_roi": [0.5, 0.0, 0.5, 0.55]},
    }), encoding="utf-8")

    class Crash(FakeBackend):
        def infer(self, frame, select=None):
            if int(frame[0, 0, 0]) >= 150:
                raise KeyboardInterrupt
            return super().infer(frame, select)

    monkeypatch.setattr(cli, "build_backend", lambda m, r: Crash())
    out = tmp_path / "ws"
    args = ["--video", str(video), "--game-id", "g", "--config", str(config), "--out", str(out), "--stage", "pose"]
    with pytest.raises(KeyboardInterrupt):
        cli.main(args)
    assert (out / "pitches" / "pitch-0001" / "pose.done.json").exists()
    assert not (out / "pitches" / "pitch-0002" / "pose.done.json").exists()

    backend = FakeBackend()
    monkeypatch.setattr(cli, "build_backend", lambda m, r: backend)
    assert cli.main(args) == 0
    assert min(backend.seen) >= 140
    assert (out / "pitches" / "pitch-0002" / "pose.done.json").exists()


def test_判定のしきい値だけ変えたら推論せずに判定をやり直す(game, tmp_path):
    assert cli.main(game["args"]) == 0
    seen = len(game["backend"].seen)
    config_path = game["args"][game["args"].index("--config") + 1]
    raw = json.loads(open(config_path, encoding="utf-8").read())
    raw["verify"] = {"min_wrist_speed": 10000.0}
    open(config_path, "w", encoding="utf-8").write(json.dumps(raw))
    assert cli.main(game["args"]) == 0
    assert len(game["backend"].seen) == seen
    event = read(game["out"] / "detection" / "pitch-events.json")["events"][0]
    assert event["is_pitch"] is False
    stages = {s["stage"]: s["skipped"] for s in read(game["out"] / "reports" / "summary.json")["stages"]}
    assert stages == {"detect": True, "pose": True, "verify": False, "render": False}


def test_縦の映像の範囲の画像は縦に長くなりすぎない(tmp_path, video_factory):
    path = write_preview(probe(video_factory([stamped(i, 240, 320) for i in range(10)])), GameConfig(), tmp_path / "a.jpg")
    assert read_image(path).shape == (1920, 1440, 3)


def test_横倒しで記録した動画も起こした向きで解析する(game, tmp_path):
    turned, out = write_turned(tmp_path / "phone.mov", frames()), tmp_path / "turned"
    assert cli.main(["--video", str(turned), "--game-id", "g2", "--config", game["args"][game["args"].index("--config") + 1], "--out", str(out)]) == 0
    assert cli.main(game["args"]) == 0
    events = [[{k: e[k] for k in ("start_frame", "end_frame", "is_pitch")} for e in read(o / "detection" / "pitch-events.json")["events"]]
              for o in (out, game["out"])]
    assert events[0] == events[1]
    clip = probe(out / "pitches" / "pitch-0001" / "clip.mp4")
    assert (clip.height, clip.width) == frames()[0].shape[:2]


def test_previewは範囲を重ねた画像だけを作り解析しない(game):
    assert cli.main(game["args"] + ["--preview"]) == 0
    image = read_image(game["out"] / "reports" / "roi-preview.jpg")
    assert image.shape[1] == 1920
    assert game["backend"].seen == []
    assert not (game["out"] / "detection").exists()
