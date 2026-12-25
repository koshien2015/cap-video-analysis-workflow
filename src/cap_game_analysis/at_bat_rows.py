"""at-bats: 1試合の投球を打席に分け、打者とカウントを付ける。

    at-bats --out analysis-workspace/games/tiny-setagaya-b-1bottom     # 打席の一覧と、確かめたほうがよい打席を見る
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from .at_bats import CHECK, FIXED, KINDS, MATCHED, AtBat, BookAtBat, BookPitch, Count, doubt_gaps, match, split
from .config import ConfigError
from .console import tolerate_unprintable
from .course import batter_side
from .course_rows import frame_size
from .evaluate import TruthError, read_events
from .inputs import Link, load_inputs, load_links, true_pitch_ids
from .labels import GROUPS, OUTCOME_LABELS, PITCH_TYPES
from .pitches import Pitch, game_config
from .posetrack import from_pose_json
from .scorebook import SIDES, at_bats
from .workspace import Workspace, read_json

HALF_LABELS = {"top": "表", "bottom": "裏"}


@dataclass(frozen=True)
class Place:
    pitch_id: str
    number: int | None
    """打席の何球目か"""
    count: Count | None
    """投げる前のボールとストライク"""
    book: BookPitch | None
    """スコアブックの同じ球。確かに対応するときだけ"""


@dataclass(frozen=True)
class AtBatRow:
    seq: int
    inning: int | None
    half: str | None
    batter: str | None
    side: str | None
    result: str
    status: str
    note: str
    pitches: tuple[Place, ...]
    order: int | None = None
    """スコアブックの、その攻撃の何番目の打席か"""
    pinned: bool = False
    """始まりを人が決めたか"""


def _side(ws: Workspace, pitch_ids: list[str], width: int) -> str | None:
    """映像から見た打者の左右。1球ごとの推定の多数決。"""
    marks, votes = game_config(ws).marks, Counter()
    for pid in pitch_ids:
        pose = read_json(ws.pitch_dir(pid) / "batter.pose.json")
        if marks and pose and (side := batter_side(from_pose_json(pose), marks, width)):
            votes[side] += 1
    best = votes.most_common(2)
    return best[0][0] if best and (len(best) == 1 or best[0][1] > best[1][1]) else None


def _row(ws: Workspace, seq: int, a: AtBat, ids: list[str], link: Link | None, width: int | None) -> AtBatRow:
    own, seen, status, notes = [ids[i] for i in a.pitches], None, a.status, []
    if width:
        seen = _side(ws, own, width)
    if a.status == CHECK:
        notes.append("投球の抜けか、結果の食い違いがありそう")
    if a.book and status != FIXED and a.book.side == SIDES[1] and seen == SIDES[0]:
        # 逆は、スコアブックが未設定なだけのことがあるので疑わない
        status = CHECK
        notes.append("打者の左右が違う（スコアブックは右、映像は左）")
    listed = a.book.pitches if a.book and (status == MATCHED or status == FIXED and a.clean) else ()
    return AtBatRow(seq, a.book and a.book.inning, link and link.half, a.book and a.book.batter, seen or (a.book and a.book.side),
                    a.result, status, "。".join(notes),
                    tuple(Place(pid, n, c, listed[n - 1] if n and n <= len(listed) else None) for pid, n, c in zip(own, a.numbers, a.counts)),
                    a.book and a.book.order, a.pinned)


def _match(kinds: list[str | None], book: list[BookAtBat], pins: dict[int, int | None]) -> list[AtBat]:
    """結び付ける回を変えて、記録の外になった打者の指定は、区切りとしてだけ使う。"""
    first = book[0].order
    known = {i: None if order is None or not 0 <= order - first < len(book) else order - first for i, order in pins.items()}
    return match(kinds, book, known)


def at_bats_of(ws: Workspace, fixes: dict[str, int | None] | None = None) -> list[AtBatRow]:
    """投球練習を除いた投球から作る。1球も結果を入力しておらず、スコアブックも無い試合は空。

    fixes を渡すと、保存してある直しの代わりに使い、守れない直しなら断る。
    """
    events, inputs, links = read_events(ws)["events"], load_inputs(ws), load_links(ws)
    results, pinned = inputs.results, inputs.at_bats if fixes is None else fixes
    outcomes = {pid: r.outcome for pid, r in results.items()}
    ids = [pid for pid in true_pitch_ids(ws, events) if outcomes.get(pid) != "no_batter"]
    if not links and not any(outcomes.get(pid) for pid in ids):
        return []
    starts = {e["pitch_id"]: e["start_sec"] for e in events}
    try:
        width = frame_size(ws)[0] if game_config(ws).marks else None
    except TruthError:
        width = None
    rows: list[AtBatRow] = []
    bounds = [*([None] if not links or links[0].from_pitch else []), *links]
    for n, link in enumerate(bounds):
        first = link.from_pitch if link else ""
        until = bounds[n + 1].from_pitch if n + 1 < len(bounds) else None
        own = [pid for pid in ids if pid >= first and (until is None or pid < until)]
        kinds = [KINDS.get(outcomes.get(pid, "")) for pid in own]
        pins = {i: pinned[pid] for i, pid in enumerate(own) if pid in pinned}
        if link:
            book = at_bats(link.book, link.half, link.inning)
            found = _match(kinds, book, pins)
            if kinds and not found:
                if fixes is not None:
                    raise TruthError("その打者の順では、残りの球を打席に分けられません。スコアブックの順に選んでください")
                found = match(kinds, book)  # 後から結果や結び付けを変えて守れなくなった直しで、試合全体を止めない
        else:
            found = split(kinds, pins)
        for a in doubt_gaps(found, [starts[pid] for pid in own]):
            rows.append(_row(ws, len(rows) + 1, a, own, link, width))
    return rows


def labelled(pitch: Pitch, place: Place | None) -> tuple[Pitch, str | None]:
    """人が結果も球種も入力していない球は、スコアブックの記録で埋める。(投球, 出どころ) を返す。"""
    if pitch.outcome or pitch.pitch_type:
        return pitch, "human"
    if place is None or place.book is None or not (place.book.outcome or place.book.pitch_type is not None):
        return pitch, None
    book = place.book
    return replace(pitch, outcome=OUTCOME_LABELS.get(book.outcome, ""), group=GROUPS.get(book.outcome, "strike"),
                   pitch_type="" if book.pitch_type is None else PITCH_TYPES[book.pitch_type]), "scorebook"


def render(rows: list[AtBatRow]) -> str:
    lines = []
    for r in rows:
        where = f"{r.inning}回{HALF_LABELS.get(r.half or '', '')} " if r.inning else ""
        counts = " ".join("?" if p.count is None else f"{p.count[0]}-{p.count[1]}" for p in r.pitches)
        lines.append(f"{r.seq:>3} [{r.status}] {where}{r.batter or f'{r.seq}人目'}（{r.side or '左右不明'}） {r.result or '結果なし'} "
                     f"{len(r.pitches)}球  {counts}" + (f"\n      {r.note}: {r.pitches[0].pitch_id if r.pitches else '投球なし'}" if r.note else ""))
    check = sum(r.status == CHECK for r in rows)
    return "\n".join([*lines, f"打席 {len(rows)}、要確認 {check}"])


def main(argv: list[str] | None = None) -> int:
    tolerate_unprintable()
    p = argparse.ArgumentParser(prog="at-bats", description="1試合の打席の一覧を見る")
    p.add_argument("--out", required=True, type=Path, help="analyze-game の作業フォルダ")
    try:
        rows = at_bats_of(Workspace(p.parse_args(argv).out))
        print(render(rows) if rows else "打席に分けられません。label-pitches で結果を入力するか、scorebook-link でスコアブックと結び付けてください")
        return 0
    except (TruthError, ConfigError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
