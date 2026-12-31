"""スコアブック（scoresheet）の1試合を読み、映像の試合と結び付ける。書き込みはしない。

    scorebook-link --out analysis-workspace/games/tiny --game https://cap-scorebook.com/game/... --half bottom --inning 1
    scorebook-link --out analysis-workspace/games/tiny --unlink

1本の動画で攻守が入れ替わるときは、入れ替わるたびに --from-pitch を付けて実行する。
"""

from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .at_bats import BALL, FOUL, HIT, OUT, OUTS, PLUNK, STRIKE, BookAtBat, BookPitch
from .console import tolerate_unprintable
from .evaluate import TruthError, read_events
from .inputs import Link, remove_links, save_link
from .labels import PITCH_TYPES
from .workspace import Workspace

API = "https://jcbl-score.com/scoresheet/api/v1"
HALVES = {"top": 1, "bottom": 0}
"""表と裏 → scoresheet の is_first"""
SIDES = {1: "右打者", 0: "左打者"}
"""登録画面の初期値が 0 なので、左は「未設定」のこともある"""
TIMEOUT_SEC = 30
LOOK, BALK = 9, 17
# scoresheet の投球の結果（batting）→ (当てはまる種類, こちらの結果)。空の種類は何でもよい
PITCHES = {**{n: (HIT, "in_play_hit") for n in (1, 2, 3, 4)}, 5: (OUT, "in_play_out"), 6: (OUT, "in_play_out"), 7: (FOUL, "foul"),
           8: (STRIKE, "swinging_strike"), 11: (STRIKE, "swinging_strike"), 12: (PLUNK, "hit_by_pitch"),
           **{n: (OUT + HIT, "") for n in (10, 13, 14)}}


def game_id_of(text: str) -> str:
    found = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", text.lower())
    if not found:
        raise TruthError(f"スコアブックの試合の URL か ID ではありません: {text}")
    return found[0]


def _get(url: str):
    # 既定の設定は環境変数 SSLKEYLOGFILE を見て、Windows では Python ごと落ちることがある。証明書の検証は既定と同じ
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_SEC, context=context) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise TruthError(f"スコアブックから読めませんでした（{exc.code}）: {url}") from exc
    except (OSError, ValueError) as exc:
        raise TruthError(f"スコアブックから読めませんでした: {url}（{exc}）") from exc


def _players(game_id: str, batters: set, api: str) -> dict:
    """game_member は先発だけの名簿。途中から出た打者がいるときは、登録選手の一覧から、その選手だけを足す。"""
    found = {p["player_id"]: p for p in _get(f"{api}/game_member/{game_id}")}
    late = batters - set(found)
    if late:
        found.update({p["id"]: p for p in _get(f"{api}/player/list") if p["id"] in late})
    return {str(n): {"name": p["name"], "side": SIDES.get(p.get("batting_side"))} for n, p in found.items()}


def fetch(game_id: str, api: str = API) -> dict:
    """公開画面と同じ、ログインの要らない口から読む。使う項目だけを残す。"""
    game = _get(f"{api}/game/{game_id}")
    batting = {half: [[a and {"player": a["player_id"], "result": a["result"]} for a in row or []]
                      for row in _get(f"{api}/batting_detail/{game_id}/{flag}")] for half, flag in HALVES.items()}
    book = {
        "date": game.get("game_date"), "teams": {"top": game.get("first_team_name"), "bottom": game.get("last_team_name")},
        "players": _players(game_id, {a["player"] for rows in batting.values() for row in rows for a in row if a}, api),
        "batting": batting,
        "pitches": [{k: p[k] for k in ("is_first", "row_number", "col_number", "count", "row", "col", "type", "batting")}
                    for p in _get(f"{api}/pitching_detail/{game_id}/detail")],
    }
    if not any(a for rows in book["batting"].values() for row in rows for a in row):
        raise TruthError(f"スコアブックに打席の記録がありません: {game_id}")
    return book


def _pitch(p: dict) -> BookPitch:
    batting, kind = int(p["batting"]), int(p["type"])
    if batting == LOOK:
        kinds, outcome = (STRIKE, "called_strike") if 0 < p["row"] < 4 and 0 < p["col"] < 4 else (BALL, "ball")
    else:
        kinds, outcome = PITCHES.get(batting, ("", ""))
    return BookPitch(kinds, outcome, kind if 0 <= kind < len(PITCH_TYPES) else None)


def at_bats(book: dict, half: str, inning: int) -> list[BookAtBat]:
    """その回の先頭の打者から、試合の終わりまでの打席。回はアウトの数で分ける。"""
    rows, result, now, outs, order = book["batting"][half], [], 1, 0, 0
    for col in range(max(map(len, rows), default=0)):
        for row, own in enumerate(rows):
            if col >= len(own) or not own[col]:
                continue
            player = book["players"].get(str(own[col]["player"]), {})
            pitches = sorted((p for p in book["pitches"] if (p["is_first"], p["row_number"], p["col_number"]) == (HALVES[half], row + 1, col + 1)
                              and int(p["batting"]) != BALK), key=lambda p: p["count"])
            code = own[col]["result"]
            if now >= inning:
                result.append(BookAtBat(order, now, player.get("name", "不明"), player.get("side"), code, tuple(map(_pitch, pitches))))
            order += 1
            outs += OUTS.get(code or 0, 0)
            if outs >= 3:
                now, outs = now + 1, 0
    if not result:
        raise TruthError(f"スコアブックに {inning}回の{'表' if half == 'top' else '裏'}の打席がありません")
    return result


def connect(ws: Workspace, text: str, half: str, inning: int, from_pitch: str = "", api: str = API) -> str:
    """スコアブックを読んで結び付け、読んだ内容の説明を返す。読めなければ、前の結び付けを残す。"""
    if from_pitch and from_pitch not in {e["pitch_id"] for e in read_events(ws)["events"]}:
        raise TruthError(f"候補に無い投球です: {from_pitch}")
    game_id = game_id_of(text)
    book = fetch(game_id, api)
    found = at_bats(book, half, inning)
    save_link(ws, game_id, Link(from_pitch, half, inning, book))
    return (f"{book['date']} {book['teams']['top']} 対 {book['teams']['bottom']}: {inning}回から {len(found)}打席"
            f"（1球ごとの記録がある打席 {sum(bool(a.pitches) for a in found)}）")


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="scorebook-link", description="スコアブックの試合を読み、映像の試合と結び付ける")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--game", help="スコアブックの試合の URL か ID")
    what.add_argument("--unlink", action="store_true", help="この映像の結び付けをすべて外す")
    p.add_argument("--half", choices=tuple(HALVES), help="映像に写っている攻撃。top は表、bottom は裏")
    p.add_argument("--inning", type=int, default=1, help="映像の最初の回")
    p.add_argument("--from-pitch", default="", help="この投球から先に当てはめる（既定は最初から）")
    p.add_argument("--api", default=API, help="読み取り先")
    args = p.parse_args(argv)
    ws = Workspace(args.out)
    try:
        read_events(ws)
        if args.unlink:
            remove_links(ws)
            print("結び付けを外しました")
            return 0
        if not args.half:
            p.error("--game には --half が要ります")
        print(connect(ws, args.game, args.half, args.inning, args.from_pitch, args.api))
        return 0
    except TruthError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
