"""学習用の環境（.venv-train）でだけ動く。"""

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from cap_game_analysis.cap_dataset import crop
from cap_game_analysis.cap_detector import prepare

torch = pytest.importorskip("torch")
ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "models" / "yolox-src").is_dir():
    pytest.skip("YOLOX のソースが無い", allow_module_level=True)
sys.path.insert(0, str(ROOT / "scripts"))
import train_cap  # noqa: E402


def _data(x, y, count=64, scale=1.0):
    images = torch.zeros(count, 3, train_cap.FULL, train_cap.FULL, dtype=torch.uint8)
    images[:, :, y - 4:y + 5, x - 4:x + 5] = 255
    return {"images": images, "caps": torch.ones(count, dtype=torch.bool), "kind": "motion",
            "centers": torch.tensor([[float(x), float(y)]] * count), "sizes": torch.full((count, 2), 9.0),
            "scales": torch.full((count,), scale), "shifts": torch.zeros(count, 2)}


@pytest.mark.parametrize("train, stretch", [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize("x, y, scale", [(200, 300, 1.0), (90, 420, 1.0), (250, 300, 1.53), (200, 300, 0.89)])
def test_拡大や反転をしても枠の中心は画像のキャップと合う(train, stretch, x, y, scale):
    torch.manual_seed(1)
    data = _data(x, y, 24, scale) | {"stretch": stretch}
    images, labels = train_cap.batch_of(data, torch.arange(24), train)
    for image, (_, cx, cy, w, h) in zip(images, labels[:, 0]):
        assert w > 0
        rows, cols = torch.nonzero(image[0] > image[0].max() * 0.75, as_tuple=True)
        side = image.shape[-1]
        if min(cx, cy) > w and max(cx, cy) < side - w:
            assert float(cols.float().mean() + 0.5) == pytest.approx(float(cx), abs=1.5)
            assert float(rows.float().mean() + 0.5) == pytest.approx(float(cy), abs=1.5)
            assert float(cols.max() - cols.min() + 1) == pytest.approx(float(w), abs=5 * max(1, scale))


def test_キャップが無いコマには枠を付けない():
    data = _data(200, 300, 4)
    data["caps"][:] = False
    _, labels = train_cap.batch_of(data, torch.arange(4), True)
    assert not labels.any()


@pytest.mark.parametrize("side", [448, 293, 502])
def test_採点の入力はtrack_capの入力と同じで検出した位置も元に戻る(tmp_path, side):
    rng = np.random.default_rng(0)
    frames = [cv2.GaussianBlur(rng.integers(0, 256, (700, 900, 3), np.uint8), (0, 0), 1.5) for _ in range(3)]
    origin, region = (120, 60), (120 + (train_cap.FULL - side) // 2, 90, side)
    np.savez(tmp_path / "g.npz", images=np.stack([[crop(f, *origin, train_cap.FULL) for f in frames]]), frames=np.array([1]), pitches=np.array(["p"]),
             has_cap=np.array([True]), centers=np.array([[250.0, 200.0]], np.float32), origin=np.array(origin), region=np.array(region),
             sizes=np.array([[9.0, 9.0]], np.float32))
    data = train_cap.load(tmp_path / "g.npz", "diff") | {"kind": "diff"}
    images, labels = train_cap.batch_of(data, torch.arange(1), False)
    same = prepare(dict(enumerate(frames)), 1, 1, region)
    assert np.abs(images[0].numpy() - same)[:, 4:-4, 4:-4].max() < 1
    assert train_cap.restored(labels[:, 0, 1:3], data, torch.arange(1))[0].tolist() == pytest.approx([250, 200], abs=0.01)


def test_差の入力では止まった物が灰色になり動いた物だけが残る():
    images = torch.full((1, 3, 8, 8), 60.0)
    images[:, :, 1, 1] = 250
    images[:, 1, 5, 5] = 250
    out = train_cap.differences(images)
    assert (out[0, 1:, 1, 1] == 128).all()
    assert (out[0, 1:, 5, 5] > 200).all()
