"""モデルの重みも GPU も使わずに確かめる。重みがあるときだけ動くテストは、最後の1つ。"""

import json

import numpy as np
import pytest
import torch

import backend
import motionagformer
import motionbert
import pose3d

MODELS = pose3d.ROOT / "models" / "pose3d"
BOTH = [motionbert.MotionBertLite, motionagformer.MotionAGFormerB]


def test_左右反転は2回で元に戻り左右の関節が入れ替わる():
    x = torch.arange(17 * 3, dtype=torch.float32).reshape(1, 1, 17, 3)
    once = backend.flip(x)
    assert torch.equal(backend.flip(once), x)
    assert once[0, 0, 13].tolist() == [-x[0, 0, 16, 0], x[0, 0, 16, 1], x[0, 0, 16, 2]]


@pytest.mark.parametrize("model", BOTH)
def test_重みが無ければ取得の仕方を案内する(model, tmp_path):
    with pytest.raises(backend.BackendError, match=f"fetch --backend {model.ID}"):
        model(tmp_path, "cpu")


@pytest.mark.parametrize("model", BOTH)
def test_中身が違うファイルは読み込まない(model, tmp_path):
    for name in model.FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x")
    with pytest.raises(backend.BackendError, match="SHA-256"):
        model(tmp_path, "cpu")


def test_GPUが使えないときに黙ってCPUに切り替えない(monkeypatch):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    with pytest.raises(backend.BackendError, match="--device cpu"):
        backend.pick_device("cuda")


def test_長さが決まったモデルには端のコマで埋めて渡し元の長さだけを返す():
    x = np.arange(5, dtype=np.float32)[:, None, None].repeat(17, 1).repeat(3, 2)
    padded, keep = motionagformer.pad(x, 9)
    assert padded[:, 0, 0].tolist() == [0, 0, 0, 1, 2, 3, 4, 4, 4]
    assert padded[keep].tolist() == x.tolist()


class Fake:
    max_frames = 243

    def describe(self):
        return {"id": "fake", "revision": "r", "weights": "w"}

    def infer(self, x):
        return x


def pose_json(count=5):
    from cap_game_analysis.backends import KEYPOINT_NAMES

    points = {n: [100.0 + 7 * k, 50.0 + 11 * k, 0.9] for k, n in enumerate(KEYPOINT_NAMES)}
    return {"schema_version": 1, "meta": {"pitch_id": "pitch-0001", "fps": 30.0, "subject": "pitcher"},
            "frames": [{"frame_index": i, "timestamp_sec": i / 30, "keypoints": points, "track_id": 1, "box": [0, 0, 300, 300],
                        "box_score": 0.9} for i in range(count)]}


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    folder = tmp_path / "games" / "g1" / "pitches" / "pitch-0001"
    folder.mkdir(parents=True)
    (folder / "pitcher.pose.json").write_text(json.dumps(pose_json()), encoding="utf-8")
    monkeypatch.setitem(pose3d.BACKENDS, "fake", lambda folder, device: Fake())
    return tmp_path


def run(workspace, *pitches):
    return pose3d.main(["infer", "--workspace", str(workspace), "--game", "g1", "--pitch", *pitches, "--backend", "fake", "--device", "cpu"])


def test_コマンドから保存し計測を別のファイルに残す(workspace):
    assert run(workspace, "pitch-0001") == 0
    [saved] = workspace.rglob("pose3d.json")
    measured = json.loads(saved.with_name("run.json").read_text(encoding="utf-8"))
    assert measured["frames"] == 5 and measured["device"] == "cpu"
    assert measured["load_sec"] >= 0 and measured["pitch_sec"] >= 0


def test_2回目は保存済みを使い計測を上書きしない(workspace, capsys):
    run(workspace, "pitch-0001")
    [measured] = workspace.rglob("run.json")
    before = measured.read_bytes()
    assert run(workspace, "pitch-0001") == 0
    assert "保存済み" in capsys.readouterr().out and measured.read_bytes() == before


def test_失敗した球があれば残りを続けて終了コードで知らせる(workspace, capsys):
    assert run(workspace, "pitch-0009", "pitch-0001") == 1
    assert "pitch-0009" in capsys.readouterr().err
    assert len(list(workspace.rglob("pose3d.json"))) == 1


def test_引き伸ばしを変えて同じ球を比べ測れなかった数も残す(workspace, capsys):
    game = workspace / "games" / "g1"
    roles = {"pitcher_roi": [0.0, 0.0, 0.4, 1.0], "batter_roi": [0.6, 0.0, 0.4, 1.0]}
    (game / "config.json").write_text(json.dumps({"roles": roles}), encoding="utf-8")
    (game / "detection").mkdir()
    events = [{"pitch_id": p, "is_pitch": True} for p in ("pitch-0001", "pitch-0002")]
    (game / "detection" / "pitch-events.json").write_text(json.dumps({"fps": 30.0, "events": events}), encoding="utf-8")
    assert pose3d.main(["compare", "--workspace", str(workspace), "--game", "g1", "--backend", "fake", "--device", "cpu",
                        "--stretch", "1", "3"]) == 1
    report = json.loads((game / "reports" / "pose3d-compare.json").read_text(encoding="utf-8"))
    assert [r["stretch"] for r in report["runs"]] == [1, 3]
    assert report["pitches"] == 2 and report["runs"][0]["failed"].keys() == {"pitch-0002"}
    assert report["runs"][0]["no_release"] == ["pitch-0001"]
    assert "3倍" in capsys.readouterr().out
    assert pose3d.main(["view", "--workspace", str(workspace), "--game", "g1"]) == 0
    assert '"runs":{"fake x1":"ok","fake x3":"ok"}' in (game / "reports" / "pose3d-view.html").read_text(encoding="utf-8")


def test_2つのモデルを同じ倍率どうしで比べる(workspace, monkeypatch):
    class Other(Fake):
        def describe(self):
            return {"id": "other", "revision": "r", "weights": "w"}

    game = workspace / "games" / "g1"
    (game / "config.json").write_text("{}", encoding="utf-8")
    (game / "detection").mkdir()
    (game / "detection" / "pitch-events.json").write_text(
        json.dumps({"fps": 30.0, "events": [{"pitch_id": "pitch-0001", "is_pitch": True}]}), encoding="utf-8")
    monkeypatch.setitem(pose3d.BACKENDS, "other", lambda folder, device: Other())
    assert pose3d.main(["compare", "--workspace", str(workspace), "--game", "g1", "--backend", "fake", "other", "--device", "cpu",
                        "--stretch", "1", "2"]) == 0
    report = json.loads((game / "reports" / "pose3d-compare.json").read_text(encoding="utf-8"))
    assert [(r["backend"], r["stretch"]) for r in report["runs"]] == [("fake", 1), ("fake", 2), ("other", 1), ("other", 2)]
    assert [(p["a"], p["b"], p["stretch"]) for p in report["pairs"]] == [("fake", "other", 1), ("fake", "other", 2)]


@pytest.mark.parametrize("model", BOTH)
def test_本物の重みは同じ入力に同じ答えを返し入力の長さを変えられる(model):
    folder = MODELS / model.ID
    if not all((folder / n).is_file() for n in model.FILES):
        pytest.skip("重みが無い")
    lifter = model(folder, "cpu")
    x = np.random.default_rng(0).uniform(-0.5, 0.5, (47, 17, 3)).astype(np.float32)
    a = lifter.infer(x)
    assert a.shape == (47, 17, 3) and np.isfinite(a).all()
    assert np.array_equal(a, lifter.infer(x))
    assert lifter.infer(x[:20]).shape == (20, 17, 3)
