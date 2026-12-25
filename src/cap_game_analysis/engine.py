"""アプリ（app/）が、試合の状態を JSON で受け取るためのコマンド。計算はここで済ませ、アプリでは数え直さない。

    cap-engine games --workspace analysis-workspace

出力の形を変えたら VERSION を上げ、app/shared/contract.ts と app/shared/samples/games.json も合わせて直す。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from .at_bat_rows import at_bats_of
from .at_bats import CHECK
from .config import ConfigError
from .console import tolerate_unprintable
from .dashboard import is_stale, page_path
from .evaluate import TruthError, read_events
from .inputs import all_points, load_inputs, load_links, true_pitch_ids
from .pitches import game_config
from .workspace import Workspace

VERSION = "engine/0.1"


@dataclass(frozen=True)
class GameStatus:
    id: str
    playedOn: str = ""
    venue: str = ""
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
    """次にすること: analyze, confirm, pitchers, results, marks, cap。無ければ None"""
    error: str | None = None


def _next(s: GameStatus, pitchers: bool, marks: bool) -> str | None:
    steps = (("analyze", s.analyzed), ("confirm", s.confirmed >= s.candidates), ("pitchers", pitchers),
             ("results", s.results >= s.pitches), ("marks", marks), ("cap", s.caps > 0 or not s.targets))
    return next((name for name, done in steps if not done), None)


def _status(ws: Workspace) -> GameStatus:
    config = game_config(ws)
    info = {"id": ws.root.name, "playedOn": config.game.played_on, "venue": config.game.venue}
    # 途中で止めた解析も区間は書いてあるので、最後に書く summary.json で見分ける
    if not (ws.reports / "summary.json").is_file():
        return GameStatus(**info, next="analyze")
    events, own, points = read_events(ws)["events"], load_inputs(ws), all_points(ws)
    pitches = true_pitch_ids(ws, events)
    outcomes = {pid: own.results[pid].outcome for pid in pitches if pid in own.results}
    targets, at_bats = [pid for pid in pitches if outcomes.get(pid) != "no_batter"], at_bats_of(ws)
    status = GameStatus(
        **info, analyzed=True, candidates=len(events),
        confirmed=sum((own.truth or {}).get(e["pitch_id"]) is not None for e in events),
        pitches=len(pitches), results=sum(bool(o) for o in outcomes.values()),
        targets=len(targets), caps=sum(bool(points.get(pid)) for pid in targets),
        atBats=len(at_bats), atBatsToCheck=sum(a.status == CHECK for a in at_bats), scorebook=bool(load_links(ws)))
    return GameStatus(**{**asdict(status), "next": _next(status, bool(config.pitchers), config.marks is not None)})


def games(workspace: Path) -> dict:
    """1試合の誤りでほかの試合まで見えなくならないよう、理由はその試合に付ける。"""
    found = []
    for folder in sorted(d for d in (workspace / "games").glob("*") if d.is_dir()):
        try:
            found.append(_status(Workspace(folder)))
        except (TruthError, ConfigError, OSError, ValueError, KeyError) as exc:
            found.append(GameStatus(folder.name, error=str(exc) or type(exc).__name__))
    found.sort(key=lambda s: (s.playedOn, s.id))
    exists = page_path(workspace).is_file()
    return {"version": VERSION, "games": [asdict(s) for s in found],
            "dashboard": {"exists": exists, "stale": exists and is_stale(workspace)}}


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="cap-engine", description="アプリのために、試合の状態を JSON で出す")
    commands = p.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("games", help="全試合の進み具合")
    listing.add_argument("--workspace", type=Path, default=Path("analysis-workspace"), help="games フォルダがある場所")
    args = p.parse_args(argv)
    try:
        print(json.dumps(games(args.workspace), ensure_ascii=False))
        return 0
    except (TruthError, OSError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
