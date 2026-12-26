"""アプリの打席とキャップの画面が使う命令。"""

import io
import json
import shutil
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from cap_game_analysis import at_bat_review, cap_cli
from cap_game_analysis.at_bat_rows import at_bats_of
from cap_game_analysis.engine import games, main
from cap_game_analysis.inputs import Video, export_inputs, load_inputs, save_video
from cap_game_analysis.matches import Match, save_match
from cap_game_analysis.video import fingerprint
from cap_game_analysis.workspace import Workspace, read_json, write_json
from test_captrack import ws  # noqa: F401
from test_course import _with_marks
from test_engine import _sample
from test_keyframes import RELEASE
from test_scorebook import ID, OUTCOMES, _labelled_game, online  # noqa: F401


@pytest.fixture
def ask(tmp_path, capsys, monkeypatch):
    """命令を1つ動かし、(終了コード, 返事か理由) を返す。"""
    def call(command, *args, body=None):
        capsys.readouterr()
        monkeypatch.setattr("sys.stdin", type("Stdin", (), {"buffer": io.BytesIO(json.dumps(body).encode())}))
        code = main([command, "--game", "g1", "--workspace", str(tmp_path), *args])
        out = capsys.readouterr()
        return code, json.loads(out.out.splitlines()[-1]) if code == 0 and out.out else out.err
    return call


def _revision(sheet):
    return sheet["videos"][0]["revision"]


def _linked(tmp_path, ask, outcomes=OUTCOMES):
    game = _labelled_game(tmp_path, outcomes)
    write_json(game.reports / "summary.json", {})
    code, sheet = ask("link", "--revision", _revision(ask("match")[1]), "--scorebook", ID, "--half", "bottom", "--inning", "1")
    assert code == 0
    return game, sheet


def _fix(ask, sheet, *fixes):
    return ask("fix-at-bats", "--revision", _revision(sheet), body=[{"pitch": f"pitch-{n:04d}", "order": order} for n, order in fixes])


def test_結果を1球間違えて要確認になった打席を直せる(tmp_path, ask, online):  # noqa: F811
    wrong = [*OUTCOMES[:4], "ball", OUTCOMES[5]]
    game, sheet = _linked(tmp_path, ask, wrong)
    assert sheet["rows"][0]["status"] == "要確認"
    assert games(tmp_path)["games"][0]["atBatsToCheck"] > 0
    code, fixed = _fix(ask, sheet, (1, 0), (6, 1))
    assert code == 0
    assert [(r["batter"], len(r["pitches"]), r["status"], r["pinned"]) for r in fixed["rows"]] == [
        ("選手1", 5, "確認済み", True), ("選手2", 1, "確認済み", True)]
    assert games(tmp_path)["games"][0]["atBatsToCheck"] == 0
    # 元に戻す
    assert _fix(ask, fixed)[1]["rows"] == sheet["rows"]
    assert load_inputs(game).at_bats == {}


def test_同じ試合の別の映像に結び付けたスコアブックを引き継ぐ(tmp_path, ask, online):  # noqa: F811
    _, sheet = _linked(tmp_path, ask)
    shutil.copytree(tmp_path / "games" / "g1", tmp_path / "games" / "g2")
    assert (sheet["scorebook"], at_bat_review.match_sheet(tmp_path, "g2")["scorebook"]) == (ID, "")
    save_match(tmp_path, Match("開幕戦", "", "", ("g1", "g2")))
    assert at_bat_review.match_sheet(tmp_path, "g2")["scorebook"] == ID


def test_打席の画面に要るものを見本と同じ形で出す(tmp_path, ask, online):  # noqa: F811
    _, sheet = _linked(tmp_path, ask, [*OUTCOMES[:4], "ball", OUTCOMES[5]])
    _, out = _fix(ask, sheet, (6, 1))
    assert out == ask("match")[1] == _sample("match.json", out)
    assert [a["batter"] for a in out["videos"][0]["links"][0]["atBats"]] == ["選手1", "選手2", "選手3", "選手1"]


def test_おかしな直しは書かずに理由を返す(tmp_path, ask, online):  # noqa: F811
    game, sheet = _linked(tmp_path, ask)
    for fixes, reason in ((((1, 1), (5, 0)), "順に選んで"), (((99, 0),), "始められない球")):
        code, error = _fix(ask, sheet, *fixes)
        assert code == 2 and reason in error
    assert load_inputs(game).at_bats == {}
    assert _fix(ask, sheet, (6, 1))[0] == 0
    code, error = _fix(ask, sheet, (1, 0))
    assert code == 2 and "先に変わっています" in error
    assert load_inputs(game).at_bats == {"pitch-0006": 1}


def test_別の攻撃に結び付け直すと打者は忘れ区切りは残す(tmp_path, ask, online):  # noqa: F811
    online[f"batting_detail/{ID}/1"] = online[f"batting_detail/{ID}/0"]
    game, sheet = _linked(tmp_path, ask)
    _, sheet = _fix(ask, sheet, (6, 1))
    args = ("--scorebook", ID, "--inning", "1")
    _, sheet = ask("link", "--revision", _revision(sheet), "--half", "bottom", *args)
    assert load_inputs(game).at_bats == {"pitch-0006": 1}
    _, sheet = ask("link", "--revision", _revision(sheet), "--half", "top", *args)
    assert load_inputs(game).at_bats == {"pitch-0006": None}
    code, sheet = ask("unlink", "--revision", _revision(sheet), "--from-pitch", "")
    assert code == 0 and sheet["videos"][0]["links"] == [] and sheet["rows"][-1]["pinned"]
    assert ask("link", "--revision", _revision(sheet), "--half", "bottom", "--scorebook", ID, "--inning", "0")[0] == 2


def test_後から守れなくなった直しで試合を止めない(tmp_path, ask, online):  # noqa: F811
    game, sheet = _linked(tmp_path, ask)
    _fix(ask, sheet, (6, 1))
    (game.reports / "at-bat-fixes.csv").write_text("pitch_id,book_order\npitch-0001,1\npitch-0006,0\n", encoding="utf-8")
    code, error = ask("match")
    assert code == 2 and "両方が直されています" in error
    load_inputs(game, force=True)
    assert [r.status for r in at_bats_of(game)] == ["一致", "一致"]
    (path,) = [p for p in export_inputs(game, tmp_path / "out") if p.name == "at-bat-fixes.csv"]
    assert path.read_text(encoding="utf-8-sig").split() == ["pitch_id,book_order", "pitch-0001,1", "pitch-0006,0"]


def test_直した打席でも1球ごとの記録で球種を埋める(tmp_path, ask, online):  # noqa: F811
    from test_scorebook import _pitch
    online[f"pitching_detail/{ID}/detail"] = [_pitch(1, 1, 1, 8, 5), _pitch(1, 1, 2, 9, 1), _pitch(1, 1, 3, 8, 0), _pitch(2, 1, 1, 1, 2)]
    game, sheet = _linked(tmp_path, ask, ["swinging_strike", "", "", "in_play_hit"])
    _fix(ask, sheet, (1, 0), (4, 1))
    assert [p.book is not None for p in at_bats_of(game)[0].pitches] == [True] * 3


@pytest.fixture
def filmed(ws, tmp_path):  # noqa: F811
    """登録した動画のある試合。"""
    made, video = ws
    _with_marks(made)
    game = Workspace(tmp_path / "games" / "g1")
    shutil.copytree(made.root, game.root)
    game.reports.mkdir(exist_ok=True)
    save_video(game, Video(str(video), fingerprint(video), 320, 240, 3.3))
    return game


def test_モデルが無くても読み取る画像を用意し見本と同じ形で出す(filmed, tmp_path, ask, capsys):
    none = ("--model", str(tmp_path / "none.onnx"))
    code, before = ask("caps", *none)
    assert code == 0 and (before["tracked"], before["placed"], before["video"], before["model"]) == (False, True, True, False)
    code, last = ask("track-caps", *none)
    assert (code, last) == (0, {"stage": "cap", "done": 1, "total": 1})
    _, out = ask("caps", *none)
    assert out == _sample("caps.json", out)
    (pitch,) = out["pitches"]
    assert pitch["frames"] == [RELEASE + k for k in range(4, 21)] and pitch["arrival"] == RELEASE + 15
    image = cv2.imdecode(np.fromfile(filmed.reports / "cap-frames" / "pitch-0001" / f"{RELEASE + 4}.jpg", np.uint8), cv2.IMREAD_COLOR)
    assert [image.shape[1], image.shape[0]] == out["view"][2:]
    (filmed.reports / "release-fixes.csv").write_text(f"pitch_id,release_frame\npitch-0001,{RELEASE + 2}\n", encoding="utf-8")
    assert ask("caps", *none)[1]["pitches"][0]["moved"]


def test_モデルがあればその位置を渡す(filmed, tmp_path, ask, monkeypatch):
    model = tmp_path / "cap.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(cap_cli, "YoloxCapDetector", lambda path, runtime: lambda images: [(0, 0, 0)] * len(images))
    monkeypatch.setattr(cap_cli, "plate_path", lambda *a: {10: (50.0, 60.0), 12: (55.0, 61.0)})
    monkeypatch.setattr(cap_cli, "build_backend", lambda *a: SimpleNamespace(infer=lambda image: []))
    assert ask("track-caps", "--model", str(model))[0] == 0
    _, out = ask("caps", "--model", str(model))
    assert out["model"] and out["pitches"][0]["auto"][0] == {"frame": RELEASE + 10, "x": 50.0, "y": 60.0}


def test_動画か位置が無ければ始める前に理由を返す(filmed, ask):
    config = read_json(filmed.root / "config.json")
    write_json(filmed.root / "config.json", {k: v for k, v in config.items() if k != "marks"})
    code, error = ask("track-caps")
    assert code == 2 and "marks" in error
    save_video(filmed, Video("Z:/none.mkv", "x", 320, 240, 3.3))
    code, error = ask("track-caps")
    assert code == 2 and "選び直してください" in error
