"""試合単位の設定。config.json から読み、既定値を補う。

座標の範囲（ROI）は画面に対する比率 (x, y, w, h) で書く。カメラが同じなら試合をまたいで使い回せる。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date
from pathlib import Path
from typing import Any

Rect = tuple[float, float, float, float]

CAMERA_VIEWS = ("behind_pitcher", "behind_catcher", "side", "front", "other")
TEAMS = ("", "own", "opponent")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ActivityConfig:
    """投球候補の粗い検出（フレーム差分）。既定値は仮の値で、実動画で調整する。"""

    long_edge: int = 480
    diff_threshold: int = 12
    smooth_sec: float = 0.3
    threshold_factor: float = 2.0
    min_activity_px: int = 20
    merge_gap_sec: float = 1.5
    pre_sec: float = 1.0
    post_sec: float = 1.5
    max_window_sec: float = 6.0
    cut_mean_diff: float = 35.0
    """画面全体の平均の差（0〜255）がこれを超えたら場面の切り替わり（編集の継ぎ目・カメラの切り替え）とみなす。"""


@dataclass(frozen=True)
class ModelConfig:
    """推論に使う重み。URL かローカルのパスを明示する（rtmlib の暗黙の既定に任せない）。

    既定の重みは学習データの利用条件を確認していない。外部提供に使う前に確認すること。
    """

    detector: str = (
        "https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/"
        "yolox_m_8xb8-300e_humanart-c2c7a14a.zip"
    )
    detector_input_size: tuple[int, int] = (640, 640)
    detector_score_threshold: float = 0.5
    pose: str = (
        "https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/"
        "rtmpose-m_simcc-body7_pt-body7_420e-256x192-e48f03d0_20230504.zip"
    )
    pose_input_size: tuple[int, int] = (192, 256)
    licence_checked: bool = False


@dataclass(frozen=True)
class RuntimeConfig:
    """実行環境。device は cpu か cuda（cuda:0 など）。スレッド数は推論と ffmpeg で別に決める。"""

    device: str = "cpu"
    inference_threads: int = 2
    ffmpeg_threads: int = 2


@dataclass(frozen=True)
class RoleConfig:
    """役割を決める範囲。投手・打者とも、範囲の中で最も大きく写る人を選ぶ。"""

    pitcher_roi: Rect | None = None
    batter_roi: Rect | None = None
    min_box_height: float = 0.08


@dataclass(frozen=True)
class VerifyConfig:
    """投球かどうかの判定。足首の上がり（胴長 S）と手首の最高速度（S 毎秒）の両方で見る。

    既定値は C1516（投手後方・97区間）の前半で決め、後半で確かめた値。撮り方が違う映像では確かめ直す。
    """

    min_ankle_lift: float = 0.8
    min_wrist_speed: float = 4.5
    min_observed_rate: float = 0.5
    review_band: float = 0.1
    """しきい値から ±10% 以内を要確認にする（C1516 で要確認 22/97 件・誤り 2 件のうち 1 件を含む）"""


@dataclass(frozen=True)
class PitcherSpan:
    """この区間から投げている投手。表と裏で入れ替わるたびに1行書く。"""

    name: str
    from_pitch: str
    person: str = ""
    """試合をまたいで同じ人を指す名前。空なら、その試合だけの投手として扱う"""
    team: str = ""
    """own（自チーム）か opponent（相手）。空なら未設定"""


@dataclass(frozen=True)
class GameInfo:
    """集計に使う試合の情報。解析の結果には影響しない。"""

    played_on: str = ""
    venue: str = ""


Point = tuple[float, float]


@dataclass(frozen=True)
class MarksConfig:
    """投手板（テープ）とホームベースの前の辺の、画面上の両端（画面に対する比率、左から右）。固定カメラなら試合ごとに1回書けばよい。"""

    rubber: tuple[Point, Point]
    plate: tuple[Point, Point]
    distance_m: float = 9.22
    """投手板からホームベースまで。野球の 18.44m の半分。会場で違えば config.json に書く"""
    arrival_sec: float = 0.5
    """リリースからホームベースに届くまでの秒数。この時刻のキャップの位置をコースとする"""


@dataclass(frozen=True)
class GameConfig:
    camera_view: str = "behind_pitcher"
    activity_roi: Rect | None = None
    activity: ActivityConfig = field(default_factory=ActivityConfig)
    models: ModelConfig = field(default_factory=ModelConfig)
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)
    roles: RoleConfig = field(default_factory=RoleConfig)
    verify: VerifyConfig = field(default_factory=VerifyConfig)
    pitchers: tuple[PitcherSpan, ...] = ()
    game: GameInfo = field(default_factory=GameInfo)
    marks: MarksConfig | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _rect(value: Any, name: str) -> Rect | None:
    if value is None:
        return None
    if not (isinstance(value, (list, tuple)) and len(value) == 4 and all(isinstance(v, (int, float)) for v in value)):
        raise ConfigError(f"{name} は [x, y, w, h] の4つの数で書いてください")
    x, y, w, h = (float(v) for v in value)
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > 1.0001 or y + h > 1.0001:
        raise ConfigError(f"{name} は画面に対する比率（0〜1）で、画面からはみ出さないように書いてください")
    return (x, y, w, h)


def _section(cls: type, raw: Any, name: str):
    if raw is None:
        return cls()
    if not isinstance(raw, dict):
        raise ConfigError(f"{name} はオブジェクトで書いてください")
    known = {f.name for f in fields(cls)}
    unknown = set(raw) - known
    if unknown:
        raise ConfigError(f"{name} に知らない項目があります: {', '.join(sorted(unknown))}")
    values = {k: (tuple(v) if isinstance(v, list) else v) for k, v in raw.items()}
    for key in ("pitcher_roi", "batter_roi"):
        if key in values:
            values[key] = _rect(raw[key], f"{name}.{key}")
    return cls(**values)


def _pitchers(raw: Any) -> tuple[PitcherSpan, ...]:
    if not isinstance(raw, (list, tuple)):
        raise ConfigError("pitchers は一覧で書いてください")
    spans = []
    for item in raw:
        if not (isinstance(item, dict) and {"name", "from_pitch"} <= set(item) <= {"name", "from_pitch", "person", "team"}
                and isinstance(item["name"], str) and isinstance(item.get("person", ""), str)
                and re.fullmatch(r"pitch-\d{4}", str(item["from_pitch"]))):
            raise ConfigError('pitchers は {"name": "投手の名前", "from_pitch": "pitch-0001"} の形で書いてください')
        if item.get("team", "") not in TEAMS:
            raise ConfigError("pitchers の team は own（自チーム）か opponent（相手）です")
        spans.append(PitcherSpan(item["name"], item["from_pitch"], item.get("person", ""), item.get("team", "")))
    return tuple(sorted(spans, key=lambda s: s.from_pitch))


def _game(raw: Any) -> GameInfo:
    info = _section(GameInfo, raw, "game")
    if not all(isinstance(v, str) for v in asdict(info).values()):
        raise ConfigError("game の項目は文字で書いてください")
    if info.played_on:
        try:
            date.fromisoformat(info.played_on)
        except ValueError as exc:
            raise ConfigError("game.played_on は 2026-12-20 の形で書いてください") from exc
    return info


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _segment(value: Any) -> tuple[Point, Point] | None:
    if not (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(p, (list, tuple)) and len(p) == 2 and all(_number(v) and 0 <= v <= 1 for v in p) for p in value)):
        return None
    left, right = ((float(x), float(y)) for x, y in value)
    return (left, right) if left[0] < right[0] else None


def _marks(raw: Any) -> MarksConfig | None:
    if raw is None:
        return None
    known = {f.name for f in fields(MarksConfig)}
    if not (isinstance(raw, dict) and {"rubber", "plate"} <= set(raw) <= known):
        raise ConfigError('marks は {"rubber": [[左x, y], [右x, y]], "plate": [[左x, y], [右x, y]]} の形で書いてください')
    rubber, plate = _segment(raw["rubber"]), _segment(raw["plate"])
    if rubber is None or plate is None:
        raise ConfigError("marks の両端は、画面に対する比率（0〜1）で、左から右の順に書いてください")
    rest = {k: raw[k] for k in known - {"rubber", "plate"} if k in raw}
    if not all(_number(v) and v > 0 for v in rest.values()):
        raise ConfigError("marks.distance_m と marks.arrival_sec は 0 より大きい数で書いてください")
    return MarksConfig(rubber, plate, **{k: float(v) for k, v in rest.items()})


def parse_config(raw: dict[str, Any]) -> GameConfig:
    known = {f.name for f in fields(GameConfig)}
    unknown = set(raw) - known
    if unknown:
        raise ConfigError(f"config.json に知らない項目があります: {', '.join(sorted(unknown))}")
    camera_view = raw.get("camera_view", "behind_pitcher")
    if camera_view not in CAMERA_VIEWS:
        raise ConfigError(f"camera_view は {', '.join(CAMERA_VIEWS)} のどれかです")
    runtime = _section(RuntimeConfig, raw.get("runtime"), "runtime")
    if not (runtime.device == "cpu" or runtime.device.startswith("cuda")):
        raise ConfigError("runtime.device は cpu か cuda（cuda:0 など）です")
    return GameConfig(
        camera_view=camera_view,
        activity_roi=_rect(raw.get("activity_roi"), "activity_roi"),
        activity=_section(ActivityConfig, raw.get("activity"), "activity"),
        models=_section(ModelConfig, raw.get("models"), "models"),
        runtime=runtime,
        roles=_section(RoleConfig, raw.get("roles"), "roles"),
        verify=_section(VerifyConfig, raw.get("verify"), "verify"),
        pitchers=_pitchers(raw.get("pitchers") or ()),
        game=_game(raw.get("game")),
        marks=_marks(raw.get("marks")),
    )


def load_config(path: Path | None, overrides: dict[str, Any] | None = None) -> GameConfig:
    raw: dict[str, Any] = {}
    if path is not None:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ConfigError(f"設定ファイルが見つかりません: {path}") from exc
        except json.JSONDecodeError as exc:
            raise ConfigError(f"設定ファイルが JSON として読めません: {path}（{exc.msg}）") from exc
    config = parse_config(raw)
    if overrides:
        runtime = replace(config.runtime, **{k: v for k, v in overrides.get("runtime", {}).items() if v is not None})
        view = overrides.get("camera_view") or config.camera_view
        config = parse_config({**config.to_dict(), "camera_view": view, "runtime": asdict(runtime)})
    return config


def digest(value: Any) -> str:
    """設定の一部から、再実行の要否を決めるための短いダイジェストを作る。"""
    def encode(obj: Any) -> Any:
        if hasattr(obj, "__dataclass_fields__"):
            return asdict(obj)
        return list(obj)

    text = json.dumps(value, sort_keys=True, ensure_ascii=False, default=encode)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
