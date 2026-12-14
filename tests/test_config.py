import json

import pytest

from cap_game_analysis.config import ConfigError, digest, load_config, parse_config


def test_既定値で読める():
    config = parse_config({})
    assert config.camera_view == "behind_pitcher"
    assert config.runtime.device == "cpu"
    assert config.models.licence_checked is False


def test_知らない項目と範囲の誤りはエラー():
    with pytest.raises(ConfigError, match="知らない項目"):
        parse_config({"foo": 1})
    with pytest.raises(ConfigError, match="知らない項目"):
        parse_config({"roles": {"pitcher": [0, 0, 1, 1]}})
    with pytest.raises(ConfigError, match="はみ出さない"):
        parse_config({"roles": {"pitcher_roi": [0.5, 0, 0.6, 1]}})
    with pytest.raises(ConfigError, match="4つの数"):
        parse_config({"activity_roi": [0, 0, 1]})
    with pytest.raises(ConfigError, match="device"):
        parse_config({"runtime": {"device": "mps"}})


def test_コマンドの指定で設定ファイルの値を上書きする(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"runtime": {"device": "cpu", "inference_threads": 1}}), encoding="utf-8")
    config = load_config(path, {"camera_view": "side", "runtime": {"device": "cuda:0", "inference_threads": None}})
    assert config.camera_view == "side"
    assert config.runtime.device == "cuda:0" and config.runtime.inference_threads == 1


def test_設定ファイルの誤りはわかるエラーにする(tmp_path):
    with pytest.raises(ConfigError, match="見つかりません"):
        load_config(tmp_path / "none.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match="JSON"):
        load_config(bad)


def test_ダイジェストは設定が同じなら同じ():
    a, b = parse_config({}), parse_config({})
    assert digest([a.activity]) == digest([b.activity])
    assert digest([a.activity]) != digest([parse_config({"activity": {"diff_threshold": 5}}).activity])
