import time

import pytest

from cap_game_analysis.at_bats import CHECK, FIXED, MATCHED, TENTATIVE, BookAtBat, BookPitch, doubt_gaps, long_gaps, match, split

# 実際の試合の並び（2イニング、投球の抜けなし）。名前は架空
SEEN = ["BSSS", "BBSH", "BSBSH", "BBSSBS", "SSBBBB", "SBFH", "H", "SBO"]
RESULTS = [1, 5, 5, 1, 2, 6, 6, 4]


def _book(results, **kw):
    return [BookAtBat(i, 1, f"打者{i % 5 + 1}", "右打者", r, **kw) for i, r in enumerate(results)]


def _owners(at_bats):
    return {i: a.book.order for a in at_bats for i in a.pitches}


def test_抜けが無ければ全部の打席が一致しカウントが付く():
    found = match("".join(SEEN), _book(RESULTS + [1, 1]))
    assert [len(a.pitches) for a in found] == [len(s) for s in SEEN]
    assert {a.status for a in found} == {MATCHED}
    assert found[4].counts == ((0, 0), (0, 1), (0, 2), (1, 2), (2, 2), (3, 2))
    assert found[4].numbers == (1, 2, 3, 4, 5, 6)
    assert found[0].result == "三振" and found[0].book.batter == "打者1"


def test_どの1球が抜けても離れた打席は変わらない():
    seen, book = "".join(SEEN), _book(RESULTS)
    right = _owners(match(seen, book))
    silent = []
    for lost in range(len(seen)):
        found = match(seen[:lost] + seen[lost + 1:], book)
        status = {a.book.order: a.status for a in found}
        for a in found:
            for i, count in zip(a.pitches, a.counts):
                original = i + (i >= lost)
                assert abs(right[original] - a.book.order) <= 1
        if status.get(right[lost]) == MATCHED:
            silent.append(seen[lost])
        assert all(s == MATCHED for j, s in status.items() if abs(j - right[lost]) > 2)
    # 決着に関わらないボールなどは、打席の結果だけでは抜けたことが分からない
    assert "H" not in silent and "O" not in silent
    assert set(silent) <= {"B", "S", "F"}


def test_偶然つじつまが合う抜けは投球の間隔で気づく():
    # 1人目の3つ目のストライクが抜けると、2人目の BBS で三振が成り立ってしまう
    seen, starts = "BSS" + "BBSH", [0, 16, 32, 80, 96, 112, 128]
    found = match(seen, _book([1, 5]))
    assert found[0].status == MATCHED and len(found[0].pitches) == 6
    found = doubt_gaps(found, long_gaps(starts))
    assert found[0].status == CHECK
    assert found[0].counts == ((0, 0), (1, 0), (1, 1), None, None, None)
    assert found[1].status == MATCHED


def test_打席の間の長い空きは疑わない():
    found = doubt_gaps(match("SSS" + "SSS", _book([1, 1])), long_gaps([0, 16, 32, 200, 216, 232]))
    assert [a.status for a in found] == [MATCHED, MATCHED]


def test_抜けた場所が決まらなければその間のカウントは空にする():
    (found,) = match("BSS", _book([1]))
    assert found.status == CHECK
    assert found.counts[0] is None
    assert match("SBBB", _book([2]))[0].counts[-1] is None


def test_結果の入力が食い違えば要確認にする():
    found = match("BSSS" + "BO" + "SSS", _book([1, 5, 1]))
    assert [a.status for a in found] == [MATCHED, CHECK, MATCHED]
    assert [len(a.pitches) for a in found] == [4, 2, 3]


def test_結果が分からない球はどの結果とも食い違わない():
    found = match(["B", "S", None, "S", "H"], _book([1, 5]))
    assert [a.status for a in found] == [MATCHED, MATCHED]
    assert found[0].counts == ((0, 0), (1, 0), (1, 1), (1, 2))


def test_打席の結果が未入力や敬遠でも次の打席と分かれる():
    found = match("SSSH", _book([1, 17, 5]))
    assert [len(a.pitches) for a in found] == [3, 0, 1]
    assert found[2].status == MATCHED


def test_1球ごとの記録があれば抜けた球の場所まで決まる():
    pitches = tuple(BookPitch(k, "", t) for k, t in zip("BSFBH", (0, 1, 2, 3, 5)))
    book = [BookAtBat(0, 1, "打者1", None, 5, pitches), BookAtBat(1, 1, "打者2", None, 1, tuple(BookPitch("S", "", 0) for _ in range(3)))]
    found = match("BSBH" + "SSS", book)
    assert found[0].numbers == (1, 2, 4, 5)
    assert found[0].counts == ((0, 0), (1, 0), (1, 2), (2, 2))
    assert [a.status for a in found] == [CHECK, MATCHED]


def test_映像が打席の途中で終われば最後の打席だけ要確認になる():
    found = match("BSSSBS", _book([1, 1, 1]))
    assert [a.status for a in found] == [MATCHED, CHECK]


def test_スコアブックが無ければカウントで仮に区切る():
    found = split("BSSS" + "SSBBBB" + "D" + "BS")
    assert [a.result for a in found] == ["三振", "四球", "死球", ""]
    assert {a.status for a in found} == {TENTATIVE}
    found = split(["B", None, "S", "H", "S"])
    assert found[0].counts == ((0, 0), (1, 0), None, None) and found[1].counts == ((0, 0),)


def test_投球が無ければ打席も無い():
    assert match("", _book([1])) == [] and split("") == []


def test_人が決めた打席の始まりと打者を守り残りだけを割り当て直す():
    # 1人目の三振の球をボールと打ち間違えると、2人目の球まで1人目に入る
    seen, book = "BSSB" + "SSS" + "BBH", _book([1, 1, 5])
    assert _owners(match(seen, book)).get(3) != 0 or match(seen, book)[0].status == CHECK
    found = match(seen, book, {0: 0, 4: 1})
    assert [a.pitches for a in found] == [(0, 1, 2, 3), (4, 5, 6), (7, 8, 9)]
    assert [a.status for a in found] == [FIXED, MATCHED, MATCHED]
    assert [a.pinned for a in found] == [True, True, False]
    assert found[1].counts == ((0, 0), (0, 1), (0, 2))


def test_打者を決めなければ区切りだけを守る():
    seen, book = "BSS" + "BBSH", _book([1, 5])
    found = match(seen, book, {3: None})
    assert [a.pitches for a in found] == [(0, 1, 2), (3, 4, 5, 6)]
    assert found[0].status == CHECK and found[1].status == FIXED


def test_映像に1球も無い打席を飛ばして打者を決められる():
    found = match("SSS" + "BBH", _book([1, 5, 5]), {3: 2})
    assert [(a.pitches, a.status) for a in found] == [((0, 1, 2), MATCHED), ((), CHECK), ((3, 4, 5), FIXED)]


def test_かなわない決め方は割り当てを返さない():
    assert match("SSS" + "SSS", _book([1, 1]), {0: 1, 3: 0}) == []


def test_決めた打席は間隔が長くても疑わない():
    found = doubt_gaps(match("BSS" + "BBSH", _book([1, 5]), {0: 0, 3: 1}), long_gaps([0, 90, 100, 110, 120, 130, 140]))
    assert [a.status for a in found] == [FIXED, FIXED]


def test_スコアブックが無くても人が決めた所で区切る():
    found = split("BSS" + "BBSH", {3})
    assert [a.pitches for a in found] == [(0, 1, 2), (3, 4, 5, 6)]
    assert [(a.result, a.pinned) for a in found] == [("", False), ("打球（安打）", True)]
    assert found[1].counts[0] == (0, 0) and {a.status for a in found} == {TENTATIVE}


def test_1試合分でも数秒で終わる():
    begun = time.perf_counter()
    found = match("".join(SEEN) * 4, _book(RESULTS * 4))
    assert len(found) == 32 and time.perf_counter() - begun < 5
