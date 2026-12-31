"""動画の登録と、試合の設定（config.json）の読み書き。アプリの登録と設定の画面が、cap-engine を通して使う。

動画はコピーせず、今の場所のまま使う。場所は inputs.sqlite の videos に覚える。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

from .camera import solve_camera
from .config import ConfigError, GameConfig, parse_config
from .course import AUTO_POINTS
from .evaluate import TruthError
from .inputs import Video, load_inputs, load_video, save_video
from .matches import Match, check_match, load_matches, write_match
from .pipeline import stale_stages
from .video import VideoError, find_tool, fingerprint, probe, shown_size
from .workspace import Workspace, read_json, write_json

SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".m4v"}


def _games(workspace: Path) -> list[Workspace]:
    return [Workspace(d) for d in sorted((workspace / "games").glob("*")) if d.is_dir()]


def game_of(workspace: Path, game: str) -> Workspace:
    """名前をそのまま場所に使わず、ある試合の中から選ぶ。"""
    found = next((ws for ws in _games(workspace) if ws.root.name == game), None)
    if found is None:
        raise TruthError(f"試合がありません: {game}")
    return found


def _owners(workspace: Path) -> dict[str, str]:
    return {v.video_id: ws.root.name for ws in _games(workspace) if (v := load_video(ws))}


def list_videos(workspace: Path, folder: Path) -> list[dict]:
    """フォルダの直下の動画と、登録済みならその試合。新しい順。"""
    owners, found = _owners(workspace), []
    for path in folder.iterdir():
        if path.is_file() and path.suffix.lower() in SUFFIXES:
            stat = path.stat()
            found.append({"path": str(path.resolve()), "name": path.name, "bytes": stat.st_size, "modified": stat.st_mtime,
                          "game": owners.get(fingerprint(path))})
    return sorted(found, key=lambda v: -v["modified"])


def _runtime() -> dict[str, Any]:
    """GPU が使える PC なら GPU で解析する。使えるかは実行のときにも確かめる。"""
    import onnxruntime as ort

    if shutil.which("nvidia-smi") is None or "CUDAExecutionProvider" not in ort.get_available_providers():
        return {}
    return {"runtime": {"device": "cuda:0", "inference_threads": 4, "ffmpeg_threads": 4}}


def _open_video(path: Path) -> Video:
    if not path.is_absolute():
        raise VideoError("動画の場所は、途中を省かずに書いてください（フルパス）")
    info = probe(path)
    return Video(str(path.resolve()), fingerprint(path), info.width, info.height, round(info.timestamps[-1], 3))


def _shown_video(ws: Workspace) -> Video | None:
    """登録した動画。前の版は縦撮りの動画の縦横を逆に登録していたので、大きさは動画から読み直す。"""
    video = load_video(ws)
    if video is None or not Path(video.path).is_file():
        return video
    try:
        width, height = shown_size(Path(video.path))
    except VideoError:
        return video
    return replace(video, width=width, height=height)


def _free_folder(workspace: Path, match: Match) -> str:
    """1本目は試合の名前のまま、2本目からは番号を付ける。"""
    used = {ws.root.name.lower() for ws in _games(workspace)}
    names = [f"{match.name[:55]}-{n}" for n in range(max(len(match.videos) + 1, 2), len(used) + len(match.videos) + 3)]
    return next(n for n in (names if match.videos else [match.name, *names]) if n.lower() not in used)


def register(workspace: Path, name: str, path: Path, played_on: str = "", venue: str = "", copy_from: str = "", add: bool = False) -> str:
    """新しい試合か、add ならある試合に映像を足し、映像のフォルダの名前を返す。

    copy_from を渡すと、同じ会場で撮った映像の範囲と位置を写す。範囲と位置は画面に対する比率なので、縦と横の映像の間では写せない。
    """
    matches = load_matches(workspace)
    known = next((m for m in matches if m.name.lower() == name.lower()), None)
    if add and known is None:
        raise ConfigError(f"試合がありません: {name}")
    if known and not add:
        raise ConfigError(f"同じ名前の試合があります: {name}")
    if known is None:
        known = Match(name, played_on, venue, ())
        check_match(known)
    game = _free_folder(workspace, known)
    raw: dict[str, Any] = {"camera_view": "behind_pitcher", **_runtime()}
    if copy_from:
        origin = game_of(workspace, copy_from)
        source = read_json(origin.root / "config.json") or {}
        raw |= {k: source[k] for k in ("camera_view", "activity_roi", "activity", "roles", "verify", "marks") if k in source}
    parse_config(raw)
    video = _open_video(path)
    if owner := _owners(workspace).get(video.video_id):
        raise ConfigError(f"この動画は {owner} として登録済みです")
    if copy_from and (copied := _shown_video(origin)) and (copied.width < copied.height) != (video.width < video.height):
        raise ConfigError(f"{copy_from} とは映像の向き（縦と横）が違うので、位置を写せません。「位置の設定」で「新しく決める」を選んでください")
    ws = Workspace(workspace / "games" / game)
    # 先に書く。ここで失敗しても、中身の無い試合が一覧に残らない
    save_video(ws, video)
    write_match(workspace, replace(known, videos=(*known.videos, game)), matches)
    write_json(ws.root / "config.json", raw, indent=2)
    return game


def relocate(workspace: Path, game: str, path: Path) -> None:
    """動画を動かしたとき、新しい場所を覚える。違う動画なら断る。"""
    ws = game_of(workspace, game)
    known, video = load_video(ws), _open_video(path)
    if known and known.video_id != video.video_id:
        raise VideoError(f"{game} で使っている動画と中身が違います: {path.name}")
    if owner := _owners(workspace).get(video.video_id, game):
        if owner != game:
            raise ConfigError(f"この動画は {owner} として登録済みです")
    save_video(ws, video)


def _raw(ws: Workspace) -> dict[str, Any]:
    raw = read_json(ws.root / "config.json")
    if raw is None:  # 解析に別の場所の設定を使った試合
        raw = {k: v for k, v in (read_json(ws.root / "config.used.json") or {}).items() if k != "game_id"}
    return raw


def _revision(ws: Workspace) -> str:
    path = ws.root / "config.json"
    return hashlib.sha256(path.read_bytes() if path.is_file() else b"").hexdigest()[:16]


def _pitch_ids(ws: Workspace) -> list[str]:
    return [e["pitch_id"] for e in (read_json(ws.detection / "pitch-events.json") or {}).get("events", [])]


def is_analyzed(ws: Workspace) -> bool:
    """途中で止めた解析も区間は書いてあるので、最後に書く summary.json で見分ける。"""
    return (ws.reports / "summary.json").is_file()


def has_inputs(ws: Workspace) -> bool:
    own = load_inputs(ws)
    return any((own.truth, own.results, own.release_fixes, own.points, own.speeds, own.at_bats, own.catch_fixes))


def settings(workspace: Path, game: str) -> dict:
    ws = game_of(workspace, game)
    config, video = parse_config(_raw(ws)), _shown_video(ws)
    people = {}
    for other in _games(workspace):
        try:
            known = parse_config(_raw(other))
        except (ConfigError, ValueError):
            continue  # 壊れた試合は一覧で知らせる。候補が減るだけなので、ここでは止めない
        people |= {s.person: s.name for s in known.pitchers if s.person}
    marks = config.marks
    return {
        "game": game, "revision": _revision(ws), "analyzed": is_analyzed(ws),
        "remaining": stale_stages(ws, video.video_id if video else "", config),
        "values": {
            "activityRoi": config.activity_roi,
            "pitcherRoi": config.roles.pitcher_roi, "batterRoi": config.roles.batter_roi,
            "rubber": list(marks.rubber) if marks else [], "plate": list(marks.plate) if marks else [],
            "pitchers": [{"name": s.name, "fromPitch": s.from_pitch, "person": s.person, "team": s.team} for s in config.pitchers],
        },
        "video": video and {"path": video.path, "name": Path(video.path).name, "found": Path(video.path).is_file(),
                            "width": video.width, "height": video.height, "durationSec": video.duration_sec},
        "pitches": _pitch_ids(ws),
        "people": [{"person": person, "name": name} for person, name in sorted(people.items())],
    }


def _merged(raw: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """画面で決める項目だけを入れ替え、手で書いたほかの項目は残す。"""
    new = {**raw,
           "roles": {**raw.get("roles", {}), "pitcher_roi": values["pitcherRoi"], "batter_roi": values["batterRoi"]},
           "activity_roi": values["activityRoi"],
           "pitchers": [{"name": p["name"], "from_pitch": p["fromPitch"], **{k: p[k] for k in ("person", "team") if p[k]}}
                        for p in values["pitchers"]]}
    if bool(values["rubber"]) != bool(values["plate"]):
        raise ConfigError("投手板とベースの位置は、両方とも決めてください")
    new["marks"] = {**(raw.get("marks") or {}), "rubber": values["rubber"], "plate": values["plate"]} if values["rubber"] else None
    for key in ("activity_roi", "marks"):
        if new[key] is None:
            del new[key]
    new["roles"] = {k: v for k, v in new["roles"].items() if v is not None}
    return new


def _overlap(config: GameConfig) -> bool:
    a, b = config.roles.pitcher_roi, config.roles.batter_roi
    return bool(a and b) and all(a[i] < b[i] + b[i + 2] and b[i] < a[i] + a[i + 2] for i in (0, 1))


def _check_pitchers(ws: Workspace, config: GameConfig) -> None:
    names, starts = [s.name for s in config.pitchers], [s.from_pitch for s in config.pitchers]
    if any(not name.strip() for name in names):
        raise ConfigError("投手の名前を入れてください")
    if len(set(starts)) < len(starts):
        raise ConfigError("同じ球から始まる投手が2人います")
    known = _pitch_ids(ws)
    if known and (unknown := set(starts) - set(known)):
        raise ConfigError(f"この試合に無い球です: {', '.join(sorted(unknown))}")


def check_order(ws: Workspace, stale: list[str]) -> None:
    """区間を切り出し直すと投球の番号がずれ、入力が別の球に付いてしまう。"""
    if "detect" in stale and has_inputs(ws):
        raise ConfigError("この試合には入力があるので、「動きを見る範囲」は変えられません。変えると投球の番号がずれ、入力が別の球に付きます")


def save_settings(workspace: Path, game: str, values: dict[str, Any], revision: str, check: bool) -> list[str]:
    """設定を書き、影響の説明を返す。check なら書かずに、説明だけを返す。"""
    ws = game_of(workspace, game)
    if revision != _revision(ws):
        raise ConfigError("この試合の設定は、ほかの画面か手で先に変わっています。読み直してください")
    raw = _raw(ws)
    new = _merged(raw, values)
    old_config, config, video = parse_config(raw), parse_config(new), _shown_video(ws)
    _check_pitchers(ws, config)
    if config.marks and video:
        solve_camera(config.marks, (video.width, video.height))  # 押し間違いなら、ここで止まる
    notes = []
    if is_analyzed(ws) and video:
        before, after = (stale_stages(ws, video.video_id, c) for c in (old_config, config))
        if "detect" not in before:
            check_order(ws, after)
        if "detect" in after and "detect" not in before:
            notes.append("動きを見る範囲が変わるので、解析をもう一度実行すると、最初からやり直します")
        elif "pose" in after and "pose" not in before:
            notes.append("投手か打者の範囲が変わるので、解析をもう一度実行すると、姿勢の推定からやり直します（入力は残ります）")
    if config.marks != old_config.marks and (ws.reports / AUTO_POINTS).is_file():
        notes.append("投手板とベースの位置が変わるので、キャップの軌道をモデルで求め直してください")
    if _overlap(config):
        notes.append("投手と打者の範囲が重なっています。重なった所に立つ人を取り違えることがあります")
    if not check:
        path = ws.root / "config.json"
        if path.is_file():
            (ws.root / "config.previous.json").write_bytes(path.read_bytes())
        write_json(path, new, indent=2)
    return notes


def frame_jpeg(workspace: Path, game: str, sec: float) -> bytes:
    """位置を決めるための、その時刻の画像。"""
    video = load_video(game_of(workspace, game))
    if video is None or not Path(video.path).is_file():
        raise VideoError(f"{game} の動画が見つかりません")
    at = min(max(sec, 0.0), max(video.duration_sec - 0.5, 0.0))
    done = subprocess.run([find_tool("ffmpeg"), "-v", "error", "-ss", f"{at:.3f}", "-i", video.path, "-frames:v", "1",
                           "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"], capture_output=True, check=False)
    if done.returncode or not done.stdout:
        raise VideoError(f"{at:.1f} 秒の画像を取り出せません")
    return done.stdout


def analyze_args(workspace: Path, game: str) -> list[str]:
    """登録した動画と設定で解析するための、analyze-game の引数。"""
    ws = game_of(workspace, game)
    config, video = parse_config(_raw(ws)), load_video(ws)
    if video is None or not Path(video.path).is_file():
        raise VideoError(f"{game} の動画が見つかりません。設定の画面で選び直してください")
    if fingerprint(Path(video.path)) != video.video_id:
        raise VideoError(f"{game} の動画の中身が、登録したときと違います: {video.path}")
    if config.roles.pitcher_roi is None or config.roles.batter_roi is None:
        raise ConfigError("投手と打者の範囲を決めてください")
    check_order(ws, stale_stages(ws, video.video_id, config))
    path = ws.root / "config.json"
    if not path.is_file():
        write_json(path, _raw(ws), indent=2)
    return [f"--video={video.path}", f"--game-id={game}", f"--out={ws.root}", f"--config={path}", "--progress"]


def read_values(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError("設定を読めません") from exc
