"""投球の並びを打席に分け、カウントを付ける。ファイルにも通信にも触れない。

スコアブックがあれば、投球の抜けと食い違いが最も少なくなる割り当てを探す。
同じくらい良い割り当てが複数あるときは、そのどれでも同じになる値だけを確かなものとし、残りは None にする。
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import median

STRIKE, FOUL, BALL, OUT, HIT, PLUNK = "SFBOHD"
KINDS = {"called_strike": STRIKE, "swinging_strike": STRIKE, "foul": FOUL, "ball": BALL, "in_play_out": OUT, "in_play_hit": HIT,
         "hit_by_pitch": PLUNK}
"""1球ごとの結果 → カウントへの効き方。ここに無い結果は、どれとも食い違わないとみなす"""
MISSING, DIFFERENT, EXTRA = 1, 2, 3
"""映像に無い投球を1つ補う、結果が食い違うとみなす、どの打席の球でもないとみなす、のそれぞれの重さ"""
LONG_GAP = 1.5
"""同じ打席の中で、投球の間隔が中央値のこれだけ倍より長ければ、間の投球が抜けたか、打者が代わったと疑う。
7本の動画で、抜けの無い31打席のうち2打席に誤って印が付く。TINY 戦の2本から1球ずつ抜くと、気づかずに誤る割り当てが
50通り中12から5に減る"""
MATCHED, CHECK, TENTATIVE, FIXED = "一致", "要確認", "仮", "確認済み"
"""確認済みは、始まりと終わりの両方を人が決めた打席"""

RESULTS = {1: "三振", 2: "四球", 3: "ゴロアウト", 4: "フライアウト", 5: "一塁打", 6: "二塁打", 7: "三塁打", 8: "ホームラン", 9: "エラー", 10: "ダブルプレー",
           11: "振り逃げ", 12: "死球", 13: "エラー（二塁打）", 14: "エラー（三塁打）", 15: "打撃妨害", 16: "守備妨害", 17: "敬遠"}
"""番号は scoresheet の lib/constants/result.ts と同じ"""
OUTS = {1: 1, 3: 1, 4: 1, 10: 2, 16: 1}
_STRIKEOUT, _WALK = (1, 11), 2
_LAST = {3: OUT, 4: OUT, 10: OUT, 5: HIT, 6: HIT, 7: HIT, 8: HIT, 9: OUT + HIT, 13: OUT + HIT, 14: OUT + HIT, 12: PLUNK}
"""決着した球の種類。ここにも上の2つにも無い結果（敬遠や妨害、未入力）は、何球目で終わってもよい"""

ANY = "SFBOHD"

Count = tuple[int, int]
"""ボール、ストライク"""
_DONE = (-1, -1, -1)
_State = tuple[int, int, int]
"""ボール、ストライク、何球投げたか（1球ごとの記録があるときだけ数える）"""


@dataclass(frozen=True)
class BookPitch:
    kinds: str
    """KINDS の値のうち、当てはまるもの。空なら何でもよい"""
    outcome: str
    pitch_type: int | None


@dataclass(frozen=True)
class BookAtBat:
    """スコアブックの1打席。"""

    order: int
    inning: int
    batter: str
    side: str | None
    result: int | None
    pitches: tuple[BookPitch, ...] = ()


@dataclass(frozen=True)
class AtBat:
    pitches: tuple[int, ...]
    """この打席に入ると確かに言える投球の番号"""
    counts: tuple[Count | None, ...]
    """それぞれを投げる前のカウント。決められなければ None"""
    numbers: tuple[int | None, ...]
    """それぞれが打席の何球目か"""
    status: str
    book: BookAtBat | None
    result: str
    pinned: bool = False
    """始まりを人が決めたか"""
    clean: bool = False
    """結果の並びがスコアブックと矛盾しないか。人が決めたかどうかによらない"""


def _after(state: _State, kind: str) -> _State:
    balls, strikes, thrown = state
    if kind == BALL:
        return balls + 1, strikes, thrown
    if kind == STRIKE or kind == FOUL and strikes < 2:
        return balls, strikes + 1, thrown
    return state


def _throws(at_bat: BookAtBat, state: _State) -> Iterator[tuple[str, _State]]:
    """この打席で次に投げられる球の種類と、その後の状態。"""
    if at_bat.pitches:
        thrown = state[2]
        if thrown < len(at_bat.pitches):
            last = thrown + 1 == len(at_bat.pitches)
            for kind in at_bat.pitches[thrown].kinds or ANY:
                balls, strikes, _ = _after(state, kind)
                yield kind, _DONE if last else (balls, strikes, thrown + 1)
        return
    balls, strikes, _ = state
    if balls < 3 or at_bat.result == _WALK:
        yield BALL, _DONE if balls == 3 else _after(state, BALL)
    if strikes < 2 or at_bat.result in _STRIKEOUT:
        yield STRIKE, _DONE if strikes == 2 else _after(state, STRIKE)
    yield FOUL, _after(state, FOUL)
    for kind in _LAST.get(at_bat.result or 0, ""):
        yield kind, _DONE


def _free_end(at_bat: BookAtBat) -> bool:
    return not at_bat.pitches and at_bat.result not in (*_STRIKEOUT, _WALK, *_LAST)


Pins = Mapping[int, "int | None"]
"""人が決めた、打席の最初の球 → 何番目の打席か（区切りだけを決めたなら None）"""

Node = tuple[int, int, _State]
"""使った投球の数、打席、状態"""


def _edges(node: Node, kinds: Sequence[str | None], book: Sequence[BookAtBat], pins: Pins) -> Iterator[tuple[Node, int, bool]]:
    """(次, 重さ, 投球をこの打席に入れたか)。"""
    i, j, state = node
    if j == len(book):
        return
    if state == _DONE or _free_end(book[j]):
        yield (i, j + 1, (0, 0, 0)), 0, False
        if state == _DONE:
            return
    pinned = i in pins
    if i < len(kinds) and not pinned:
        yield (i + 1, j, state), EXTRA, False
    usable = i < len(kinds) and (not pinned or state == (0, 0, 0) and pins[i] in (None, j))
    for kind, after in _throws(book[j], state):
        if after != state:
            yield (i, j, after), MISSING, False
        if usable:
            yield (i + 1, j, after), 0 if kinds[i] in (None, kind) else DIFFERENT, True


def _rank(node: Node) -> tuple:
    i, j, (balls, strikes, thrown) = node
    return i, j, node[2] == _DONE, thrown, balls + strikes


def _best_paths(kinds: Sequence[str | None], book: Sequence[BookAtBat], pins: Pins) -> list[tuple[Node, Node, int, bool]]:
    """重さの合計が最も小さい割り当て全部に含まれる辺。"""
    start: Node = (0, 0, (0, 0, 0))
    reach, order = {start: 0}, []
    waiting: dict[tuple, set[Node]] = defaultdict(set)
    waiting[_rank(start)].add(start)
    outgoing: dict[Node, list[tuple[Node, int, bool]]] = {}
    # 辺は必ず rank の大きいほうへ進むので、小さい順に見れば、そこまでの最小の重さが決まっている
    heap = [_rank(start)]
    while heap:
        rank = heapq.heappop(heap)
        for node in waiting.pop(rank, ()):
            order.append(node)
            outgoing[node] = list(_edges(node, kinds, book, pins))
            for after, cost, _ in outgoing[node]:
                if after not in reach:
                    key = _rank(after)
                    if key not in waiting:
                        heapq.heappush(heap, key)
                    waiting[key].add(after)
                reach[after] = min(reach.get(after, 10**9), reach[node] + cost)
    # 投球を使い切れば、どの打席で終わってもよい。途中で終わるのは、投球が抜けたのと同じ重さにする
    remain = {n: (0 if n[2] in (_DONE, (0, 0, 0)) else MISSING) if n[0] == len(kinds) else 10**9 for n in order}
    for node in reversed(order):
        remain[node] = min([remain[node], *(cost + remain[after] for after, cost, _ in outgoing[node])])
    best = remain[start]
    if best >= 10**9:
        return []
    return [(node, after, cost, used) for node in order if reach[node] + remain[node] == best
            for after, cost, used in outgoing[node] if reach[node] + cost + remain[after] == best]


def _settle(found: list[AtBat], pins: Pins, count: int) -> list[AtBat]:
    """始まりと、次の打席の始まりの両方を人が決めた打席は、その間の球を全部入れて確認済みにする。"""
    starts = sorted(pins)
    first = {a.pitches[0]: j for j, a in enumerate(found) if a.pitches}
    result = list(found)
    for n, start in enumerate(starts):
        j, end = first.get(start), starts[n + 1] if n + 1 < len(starts) else count
        if j is None:
            continue
        a = replace(found[j], pinned=True)
        if first.get(end, len(found)) == j + 1:
            known = dict(zip(a.pitches, zip(a.counts, a.numbers)))
            own = tuple(range(start, end))
            a = replace(a, pitches=own, counts=tuple(known.get(i, (None, None))[0] for i in own),
                        numbers=tuple(known.get(i, (None, None))[1] for i in own), status=FIXED)
        result[j] = a
    return result


def match(kinds: Sequence[str | None], book: Sequence[BookAtBat], pins: Pins | None = None) -> list[AtBat]:
    """kinds は投球の順の KINDS の値。book は最初の投球の打席から始める。投球が1つも入らない、最後のほうの打席は返さない。

    pins を守る割り当てが無ければ（打者の順が逆など）、空を返す。
    """
    if not kinds:
        return []
    pins = pins or {}
    edges = _best_paths(kinds, book, pins)
    owners: dict[int, set[int | None]] = defaultdict(set)
    counts: dict[int, set[Count]] = defaultdict(set)
    numbers: dict[int, set[int]] = defaultdict(set)
    doubtful: set[int] = set()
    # 打席の何球目かは、その打席の始まりからの道の長さなので、辺をたどって集める
    lengths: dict[Node, set[int]] = defaultdict(set)
    lengths[(0, 0, (0, 0, 0))].add(0)
    for node, after, cost, used in edges:
        i, j, (balls, strikes, _) = node
        if after[1] != j:
            lengths[after].add(0)
            continue
        advanced = used or after[0] == i
        lengths[after] |= {n + advanced for n in lengths[node]}
        if cost:
            doubtful.add(j)
        if after[0] > i:
            owners[i].add(j if used else None)
            if used:
                counts[i].add((balls, strikes))
                numbers[i] |= {n + 1 for n in lengths[node]}
    ended = {node[1] for node, after, _, _ in edges if after[1] != node[1]} | {after[1] for _, after, _, _ in edges if after[2] == _DONE}
    for own in owners.values():
        if len(own) > 1:
            doubtful |= {j for j in own if j is not None}
    used_until = max((j for own in owners.values() for j in own if j is not None), default=-1)
    result = []
    for j in range(used_until + 1):
        own = tuple(i for i in sorted(owners) if owners[i] == {j})
        sure = j in ended and j not in doubtful
        result.append(AtBat(own, tuple(_only(counts[i]) for i in own), tuple(_only(numbers[i]) for i in own),
                            MATCHED if sure else CHECK, book[j], RESULTS.get(book[j].result or 0, ""), clean=sure))
    return _settle(result, pins, len(kinds))


def _only(values: set):
    return next(iter(values)) if len(values) == 1 else None


def long_gaps(starts: Sequence[float]) -> set[int]:
    """前の球から長く空いた球の番号。starts は1本の映像の、投球ごとの時刻（秒）。"""
    if len(starts) < 3:
        return set()
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    return {i for i, gap in enumerate(gaps, 1) if gap > LONG_GAP * median(gaps)}


def doubt_gaps(at_bats: Sequence[AtBat], after: Collection[int]) -> list[AtBat]:
    """長い空きがある打席を要確認にし、空きの後のカウントを空にする。after は、長く空いた後の球。"""
    result = []
    for a in at_bats:
        cut = next((n for n in range(1, len(a.pitches)) if a.pitches[n] in after), None)
        if cut is not None:
            blank = (None,) * (len(a.pitches) - cut)
            a = replace(a, counts=a.counts[:cut] + blank, numbers=a.numbers[:cut] + blank, status=CHECK if a.status == MATCHED else a.status)
        result.append(a)
    return result


def split(kinds: Sequence[str | None], starts: Collection[int] = ()) -> list[AtBat]:
    """スコアブックが無いとき、カウントだけで仮に区切る。starts は、人が決めた打席の最初の球。結果が分からない球から先のカウントは、その打席が終わるまで None。"""
    result, own, counts = [], [], []
    state: _State | None = (0, 0, 0)
    for i, kind in enumerate(kinds):
        own.append(i)
        counts.append(None if state is None else state[:2])
        state = None if state is None or kind is None else _after(state, kind)
        end = {OUT: "打球（アウト）", HIT: "打球（安打）", PLUNK: "死球"}.get(kind or "")
        if state and state[0] == 4:
            end = "四球"
        elif state and state[1] == 3:
            end = "三振"
        if end or i == len(kinds) - 1 or i + 1 in starts:
            result.append(AtBat(tuple(own), tuple(counts), tuple(range(1, len(own) + 1)), TENTATIVE, None, end or "",
                                own[0] in starts))
            own, counts, state = [], [], (0, 0, 0)
    return result
