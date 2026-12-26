"""アプリ（app/）が、試合の状態、入力の材料、設定を JSON で受け取るためのコマンド。計算はここで済ませ、アプリでは数え直さない。

    cap-engine games --workspace analysis-workspace
    cap-engine pitches --game c1516 --workspace analysis-workspace
    cap-engine --help                                     # ほかの命令

出力の形を変えたら VERSION を上げ、app/shared/contract.ts と app/shared/samples の見本も合わせて直す。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from . import at_bat_review, cap_review, cli, game_setup
from .at_bat_rows import at_bats_of, own_rows
from .at_bats import CHECK
from .backends import BackendError
from .cap_cli import needs_tracking, track_game
from .catch import CATCH_FILE
from .config import ConfigError
from .console import tolerate_unprintable
from .dashboard import is_stale, page_path
from .evaluate import TruthError, read_events
from .inputs import VERSION as INPUTS_VERSION
from .inputs import all_points, load_inputs, load_links, prepare_inputs, true_pitch_ids
from .keyframes import find_release, home_direction
from .labels import OUTCOMES, PITCH_TYPES, SPEED_KMH, UNCAUGHT
from .matches import Match, load_matches, save_match
from .pitch_label import zoom_center
from .mean_speed import distance_of
from .measures import prepare
from .pitches import game_config
from .posetrack import from_pose_json
from .video import VideoError
from .workspace import Workspace, read_json

VERSION = "engine/0.9"


@dataclass(frozen=True)
class GameStatus:
    """映像1本の進み具合。"""

    id: str
    analyzed: bool = False
    candidates: int = 0
    """自動で見つけた区間"""
    confirmed: int = 0
    """そのうち、投球かどうかを人が確かめた区間"""
    pitches: int = 0
    results: int = 0
    targets: int = 0
    """投球練習を除いた投球。キャップの分母"""
    caps: int = 0
    """キャップの位置が分かっている球"""
    atBats: int = 0
    atBatsToCheck: int = 0
    scorebook: bool = False
    next: str | None = None
    """次にすること: analyze, confirm, pitchers, results, atBats, marks, cap。無ければ None"""
    error: str | None = None


def _next(s: GameStatus, pitchers: bool, marks: bool) -> str | None:
    steps = (("analyze", s.analyzed), ("confirm", s.confirmed >= s.candidates), ("pitchers", pitchers),
             ("results", s.results >= s.pitches), ("atBats", not s.atBatsToCheck), ("marks", marks), ("cap", s.caps > 0 or not s.targets))
    return next((name for name, done in steps if not done), None)


def _status(ws: Workspace) -> GameStatus:
    config = game_config(ws)
    if not game_setup.is_analyzed(ws):
        return GameStatus(ws.root.name, next="analyze")
    events, own, points = read_events(ws)["events"], load_inputs(ws), all_points(ws)
    pitches = true_pitch_ids(ws, events)
    outcomes = {pid: own.results[pid].outcome for pid in pitches if pid in own.results}
    targets, at_bats = [pid for pid in pitches if outcomes.get(pid) != "no_batter"], own_rows(ws, at_bats_of(ws))
    status = GameStatus(
        ws.root.name, analyzed=True, candidates=len(events),
        confirmed=sum((own.truth or {}).get(e["pitch_id"]) is not None for e in events),
        pitches=len(pitches), results=sum(bool(o) for o in outcomes.values()),
        targets=len(targets), caps=sum(bool(points.get(pid)) for pid in targets),
        atBats=len(at_bats), atBatsToCheck=sum(a.status == CHECK for a in at_bats), scorebook=bool(load_links(ws)))
    return GameStatus(**{**asdict(status), "next": _next(status, bool(config.pitchers), config.marks is not None)})


def games(workspace: Path) -> dict:
    """1本の映像の誤りでほかまで見えなくならないよう、理由はその映像に付ける。"""
    found = []
    for folder in sorted(d for d in (workspace / "games").glob("*") if d.is_dir()):
        try:
            found.append(_status(Workspace(folder)))
        except (TruthError, ConfigError, OSError, ValueError, KeyError) as exc:
            found.append(GameStatus(folder.name, error=str(exc) or type(exc).__name__))
    matches = load_matches(workspace)
    order = {video: at for at, video in enumerate(v for m in matches for v in m.videos)}
    found.sort(key=lambda s: order[s.id])
    exists = page_path(workspace).is_file()
    return {"version": VERSION, "games": [asdict(s) for s in found],
            "matches": [{"name": m.name, "playedOn": m.played_on, "venue": m.venue, "videos": m.videos} for m in matches],
            "dashboard": {"exists": exists, "stale": exists and is_stale(workspace)}}


def pitches(workspace: Path, game: str) -> dict:
    """入力の画面に要るもの。入力そのものは、アプリが inputs.sqlite から読む。

    答えが引きずられないよう、投球かどうかとスイングの自動の判定は渡さない。
    """
    ws = game_setup.game_of(workspace, game)
    prepare_inputs(ws)
    data, roles = read_events(ws), game_config(ws).roles
    video, direction = (read_json(ws.reports / "summary.json") or {}).get("video") or {}, home_direction(roles)
    size = [video["width"], video["height"]] if video.get("width") and video.get("height") else []

    def track(pid: str, role: str):
        pose = read_json(ws.pitch_dir(pid) / f"{role}.pose.json")
        return pose and from_pose_json(pose)

    catches, found = (read_json(ws.reports / CATCH_FILE) or {}).get("frames", {}), []
    for e in data["events"]:
        pid, pitcher = e["pitch_id"], track(e["pitch_id"], "pitcher")
        found.append({"id": pid, "startFrame": e["start_frame"], "endFrame": e["end_frame"],
                      "release": find_release(pitcher, direction).frame if pitcher else None, "caught": catches.get(pid),
                      "zoom": zoom_center(track(pid, "batter"), roles, size)})
    return {"version": VERSION, "inputsVersion": INPUTS_VERSION, "game": game, "fps": data["fps"], "distanceM": distance_of(ws),
            "outcomes": [{"key": key, "label": label, "reaches": key not in UNCAUGHT} for key, label, _ in OUTCOMES],
            "pitchTypes": list(PITCH_TYPES),
            "speedKmh": list(SPEED_KMH), "pitches": found}


def _commands(p: argparse.ArgumentParser) -> None:
    commands = p.add_subparsers(dest="command", required=True)

    def add(name: str, text: str, *options: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text)
        command.add_argument("--workspace", type=Path, default=Path("analysis-workspace"), help="games フォルダがある場所")
        for option in options:
            command.add_argument(option, required=True)
        return command

    add("games", "全試合の進み具合")
    add("pitches", "1試合の、入力の画面に要るもの", "--game")
    add("videos", "登録できる動画", "--folder")
    add("save-match", "標準入力の JSON で、何本かの映像を1試合にまとめる")
    new = add("register", "動画を、新しい試合として登録する", "--match", "--video")
    new.add_argument("--add", action="store_true", help="新しく作らず、ある試合に映像を足す")
    for option in ("--played-on", "--venue", "--copy-from"):
        new.add_argument(option, default="")
    moved = add("relocate", "動画の新しい場所を覚える", "--game", "--video")
    shown = add("settings", "1試合の設定", "--game")
    save = add("save-settings", "標準入力の JSON を、試合の設定として書く", "--game", "--revision")
    save.add_argument("--check", action="store_true", help="書かずに、影響だけを返す")
    whole = add("analyze", "登録した動画を解析し、位置が決まっていればキャップの軌道も求める。進み具合を、1行に1つの JSON で標準出力に書く", "--game")
    add("match", "この映像が入る試合と、全部の映像を通した打席", "--game")
    add("fix-at-bats", "標準入力の JSON で、打席の直しを置き換える", "--game", "--revision")
    link = add("link", "スコアブックを読んで結び付ける", "--game", "--revision", "--scorebook", "--half", "--inning")
    link.add_argument("--from-pitch", default="")
    add("unlink", "その球から始まる結び付けを外す", "--game", "--revision", "--from-pitch")
    for command in (new, moved, shown, save, whole, add("caps", "1本の映像の、キャップの読み取りに要るもの", "--game"),
                    add("track-caps", "登録した動画で、キャップの軌道を求める。進み具合の出し方は analyze と同じ", "--game")):
        command.add_argument("--model", type=Path, default=Path("models/cap.onnx"), help="キャップ検出モデル")
    add("frame", "その時刻の画像（JPEG）を標準出力に書く", "--game", "--sec")


def _answer(args: argparse.Namespace) -> dict:
    root = args.workspace
    if args.command == "save-match":
        wanted = game_setup.read_values(sys.stdin.buffer.read().decode("utf-8"))
        save_match(root, Match(wanted["name"], wanted["playedOn"], wanted["venue"], tuple(wanted["videos"])))
    if args.command in ("games", "save-match"):
        return games(root)
    if args.command == "pitches":
        return pitches(root, args.game)
    if args.command == "videos":
        return {"version": VERSION, "videos": game_setup.list_videos(root, Path(args.folder))}
    if args.command == "caps":
        return {"version": VERSION, "inputsVersion": INPUTS_VERSION, **cap_review.sheet(root, args.game, args.model)}
    if args.command in ("match", "fix-at-bats", "link", "unlink"):
        if args.command == "fix-at-bats":
            at_bat_review.save_fixes(root, args.game, args.revision, sys.stdin.buffer.read().decode("utf-8"))
        elif args.command == "link":
            at_bat_review.link(root, args.game, args.revision, args.scorebook, args.half, int(args.inning), args.from_pitch)
        elif args.command == "unlink":
            at_bat_review.unlink(root, args.game, args.revision, args.from_pitch)
        return {"version": VERSION, **at_bat_review.match_sheet(root, args.game)}
    notes: list[str] = []
    if args.command == "register":
        args.game = game_setup.register(root, args.match, Path(args.video), args.played_on, args.venue, args.copy_from, args.add)
    elif args.command == "relocate":
        game_setup.relocate(root, args.game, Path(args.video))
    elif args.command == "save-settings":
        values = game_setup.read_values(sys.stdin.buffer.read().decode("utf-8"))
        notes = game_setup.save_settings(root, args.game, values, args.revision, args.check)
    return {"version": VERSION, **_settings(root, args.game, args.model), "notes": notes}


def _track(ws: Workspace, model: Path) -> None:
    track_game(ws, model, lambda m: print(m, file=sys.stderr, flush=True), cli.print_progress)


def _prepare(ws: Workspace) -> None:
    """解析の結果はもうできているので、ここで失敗しても解析の失敗にはしない。画面を開いたときに計算する。"""
    try:
        prepare(ws)
    except (TruthError, ConfigError, OSError, ValueError, KeyError) as exc:
        print(f"コースと姿勢の計算は、画面を開いたときに行います: {exc}", file=sys.stderr)


def _analyze(root: Path, game: str, model: Path) -> int:
    """姿勢の推定と動画の切り出しに続けて、位置が決まっていれば、キャップの軌道も求める。"""
    code, ws = cli.main(game_setup.analyze_args(root, game)), game_setup.game_of(root, game)
    if code == 0 and needs_tracking(ws, model):
        _track(ws, model)
    if code == 0:
        _prepare(ws)
    return code


def _settings(root: Path, game: str, model: Path) -> dict:
    found, ws = game_setup.settings(root, game), game_setup.game_of(root, game)
    # 投球の判定からやり直すなら、軌道も求め直しになる
    placed, again = bool(found["values"]["rubber"]), "verify" in found["remaining"]
    if placed and (again or needs_tracking(ws, model)):
        found["remaining"].append("cap")
    return found


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="cap-engine", description="アプリのために、試合の状態を JSON で出す")
    _commands(p)
    args = p.parse_args(argv)
    try:
        if args.command == "analyze":
            return _analyze(args.workspace, args.game, args.model)
        if args.command == "track-caps":
            ws = game_setup.game_of(args.workspace, args.game)
            _track(ws, args.model)
            _prepare(ws)
        elif args.command == "frame":
            sys.stdout.buffer.write(game_setup.frame_jpeg(args.workspace, args.game, float(args.sec)))
        else:
            print(json.dumps(_answer(args), ensure_ascii=False))
        return 0
    except (TruthError, ConfigError, VideoError, BackendError, OSError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
