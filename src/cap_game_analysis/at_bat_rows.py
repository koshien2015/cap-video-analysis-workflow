"""at-bats: 1試合の投球を、全部の映像を通して打席に分け、打者とカウントを付ける。

    at-bats --out analysis-workspace/games/tiny-setagaya-b-1bottom     # 打席の一覧と、確かめたほうがよい打席を見る
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path

from .at_bats import CHECK, FIXED, KINDS, MATCHED, AtBat, BookAtBat, BookPitch, Count, doubt_gaps, long_gaps, match, split
from .config import ConfigError, MarksConfig
from .console import tolerate_unprintable
from .course import batter_side
from .course_rows import frame_size
from .evaluate import TruthError, read_events
from .inputs import Link, load_inputs, load_links, true_pitch_ids
from .labels import GROUPS, OUTCOME_LABELS, PITCH_TYPES
from .matches import match_of
from .pitches import Pitch, game_config
from .posetrack import from_pose_json
from .scorebook import SIDES, at_bats
from .workspace import Workspace, read_json

HALF_LABELS = {"top": "表", "bottom": "裏"}


@dataclass(frozen=True)
class Place:
    video: str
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
    """試合の何番目の打席か"""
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


@dataclass(frozen=True)
class _Video:
    ws: Workspace
    links: list[Link]
    outcomes: dict[str, str]
    pins: dict[str, int | None]
    starts: dict[str, float]
    ids: list[str]
    """投球練習を除いた投球"""
    unfinished: bool
    """最後の投球より後に、投球かどうかをまだ決めていない区間があるか"""
    marks: MarksConfig | None
    width: int


@dataclass(frozen=True)
class _Ball:
    video: _Video
    pitch_id: str


def _side(own: list[_Ball]) -> str | None:
    """映像から見た打者の左右。1球ごとの推定の多数決。"""
    votes = Counter()
    for video, pid in ((b.video, b.pitch_id) for b in own if b.video.marks):
        pose = read_json(video.ws.pitch_dir(pid) / "batter.pose.json")
        if pose and (side := batter_side(from_pose_json(pose), video.marks, video.width)):
            votes[side] += 1
    best = votes.most_common(2)
    return best[0][0] if best and (len(best) == 1 or best[0][1] > best[1][1]) else None


def _row(seq: int, a: AtBat, balls: list[_Ball], link: Link | None) -> AtBatRow:
    own, status, notes = [balls[i] for i in a.pitches], a.status, []
    seen = _side(own)
    if a.status == CHECK:
        notes.append("投球の抜けか、結果の食い違いがありそう")
    if a.book and status != FIXED and a.book.side == SIDES[1] and seen == SIDES[0]:
        # 逆は、スコアブックが未設定なだけのことがあるので疑わない
        status = CHECK
        notes.append("打者の左右が違う（スコアブックは右、映像は左）")
    listed = a.book.pitches if a.book and (status == MATCHED or status == FIXED and a.clean) else ()
    return AtBatRow(seq, a.book and a.book.inning, link and link.half, a.book and a.book.batter, seen or (a.book and a.book.side),
                    a.result, status, "。".join(notes),
                    tuple(Place(b.video.ws.root.name, b.pitch_id, n, c, listed[n - 1] if n and n <= len(listed) else None) for b, n, c in zip(own, a.numbers, a.counts)),
                    a.book and a.book.order, a.pinned)


def _match(kinds: list[str | None], book: list[BookAtBat], pins: dict[int, int | None]) -> list[AtBat]:
    """結び付ける回を変えて、記録の外になった打者の指定は、区切りとしてだけ使う。"""
    first = book[0].order
    known = {i: None if order is None or not 0 <= order - first < len(book) else order - first for i, order in pins.items()}
    return match(kinds, book, known)


def _load(ws: Workspace) -> _Video:
    events, inputs, config = read_events(ws)["events"], load_inputs(ws), game_config(ws)
    outcomes = {pid: r.outcome for pid, r in inputs.results.items()}
    try:
        marks, width = config.marks, frame_size(ws)[0] if config.marks else 0
    except TruthError:
        marks, width = None, 0
    ids = [pid for pid in true_pitch_ids(ws, events) if outcomes.get(pid) != "no_batter"]
    truth = inputs.truth
    unfinished = truth is not None and any(truth.get(e["pitch_id"]) is None for e in events if not ids or e["pitch_id"] > ids[-1])
    return _Video(ws, load_links(ws), outcomes, inputs.at_bats, {e["pitch_id"]: e["start_sec"] for e in events},
                  ids, unfinished, marks, width)


def _videos_of(ws: Workspace) -> list[_Video]:
    """同じ試合の映像。ほかの映像がまだ解析していないか読めなくても、この映像の打席は出す。"""
    found = []
    for name in match_of(ws).videos:
        try:
            found.append(_load(ws if name == ws.root.name else Workspace(ws.root.parent / name)))
        except (TruthError, ConfigError, OSError):
            if name == ws.root.name:
                raise
    return found


def _segments(videos: list[_Video]) -> list[tuple[Link | None, list[_Ball]]]:
    """同じ結び付けを当てはめる球のまとまり。結び付けの無い映像は、前の映像の続きとみなす。

    結び付けも結果も無い映像は、区切る手がかりが無いので省く。前の映像の入力が途中なら、
    間の球を飛ばしてつなぐと打席の結果まで変わるので、カウントだけの区切りはつながない。
    """
    result: list[tuple[Link | None, list[_Ball]]] = [(None, [])]
    for video in videos:
        links = list(video.links)
        known = any(video.outcomes.get(pid) for pid in video.ids)
        for pid in video.ids:
            while links and links[0].from_pitch <= pid:
                result.append((links.pop(0), []))
            if result[-1][0] or known:
                result[-1][1].append(_Ball(video, pid))
        result += [(link, []) for link in links]
        if video.unfinished and not result[-1][0]:
            result.append((None, []))
    return [(link, balls) for link, balls in result if balls]


def _gaps(balls: list[_Ball]) -> set[int]:
    """長く空いた後の球。間隔は映像ごとに比べる。映像の間がどれだけ空いたかは分からないので、問わない。"""
    result: set[int] = set()
    first = 0
    for _, group in groupby(balls, key=lambda b: b.video.ws.root):
        starts = [b.video.starts[b.pitch_id] for b in group]
        result |= {first + i for i in long_gaps(starts)}
        first += len(starts)
    return result


def at_bats_of(ws: Workspace, fixes: dict[str, int | None] | None = None) -> list[AtBatRow]:
    """この映像が入る試合の全部の打席。映像をまたぐ打席も1つにつなぐ。手がかりが無い試合は空。

    fixes を渡すと、この映像に保存してある直しの代わりに使い、守れない直しなら断る。
    """
    videos = [replace(v, pins=fixes) if fixes is not None and v.ws.root == ws.root else v for v in _videos_of(ws)]
    rows: list[AtBatRow] = []
    for link, balls in _segments(videos):
        kinds = [KINDS.get(b.video.outcomes.get(b.pitch_id, "")) for b in balls]
        pins = {i: b.video.pins[b.pitch_id] for i, b in enumerate(balls) if b.pitch_id in b.video.pins}
        if link:
            book = at_bats(link.book, link.half, link.inning)
            found = _match(kinds, book, pins)
            if not found:
                if fixes is not None and any(b.video.ws.root == ws.root for b in balls):
                    raise TruthError("その打者の順では、残りの球を打席に分けられません。スコアブックの順に選んでください")
                found = match(kinds, book)  # 後から結果や結び付けを変えて守れなくなった直しで、試合全体を止めない
        else:
            found = split(kinds, pins)
        for a in doubt_gaps(found, _gaps(balls)):
            rows.append(_row(len(rows) + 1, a, balls, link))
    return rows


def own_rows(ws: Workspace, rows: list[AtBatRow]) -> list[AtBatRow]:
    """この映像に球がある打席。ほかの映像の球は除く。映像が1本の試合では、球の無い打席も残す。"""
    alone = len(match_of(ws).videos) == 1
    cut = [replace(r, pitches=tuple(p for p in r.pitches if p.video == ws.root.name)) for r in rows]
    return [r for r in cut if r.pitches or alone]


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
