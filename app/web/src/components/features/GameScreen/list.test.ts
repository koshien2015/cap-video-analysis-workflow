import { expect, test } from "vitest";

import { matchSheetSchema, type MatchRow } from "../../../../../shared/at-bats";
import { EMPTY_INPUT, pitchInputsSchema, type PitchInput } from "../../../../../shared/inputs";
import matchSample from "../../../../../shared/samples/match.json";
import sheetSample from "../../../../../shared/samples/pitches.json";
import { ballsOf, buildList, isLeft, shownList } from "./list";

const base = matchSheetSchema.parse(matchSample);
const [template] = sheetSample.pitches;
const sheetOf = (game: string, count: number) =>
  pitchInputsSchema.parse({
    ...sheetSample,
    game,
    inputs: {},
    bounces: {},
    pitches: Array.from({ length: count }, (_, i) => ({ ...template, id: `pitch-000${i + 1}` })),
  });
const row = (seq: number, ...pitches: [string, number][]): MatchRow => ({
  ...(base.rows[0] as MatchRow),
  seq,
  pitches: pitches.map(([video, n]) => ({ video, id: `pitch-000${n}`, count: [0, 0] as [number, number], booked: "" })),
});
const as = (patch: Partial<PitchInput>) => ({ ...EMPTY_INPUT, ...patch });
const hit = as({ isPitch: true, outcome: "in_play_hit", pitchType: 0 });
const shape = (list: ReturnType<typeof buildList>) =>
  list.map((v) => v.blocks.map((b) => [b.row?.seq ?? null, b.continued, b.balls.map((x) => Number(x.number)).join()]));

const videos = [
  { id: "a", analyzed: true, revision: "a1", links: [], fixes: [] },
  { id: "b", analyzed: true, revision: "b1", links: [], fixes: [] },
];

test("解析した直後は、未確認の区間が並ぶ", () => {
  const list = buildList({ ...base, videos, rows: [] }, { a: sheetOf("a", 3), b: sheetOf("b", 1) }, {});
  expect(shape(list)).toEqual([[[null, false, "1,2,3"]], [[null, false, "1"]]]);
  expect(ballsOf(list).every((b) => b.state === "未確認" && isLeft(b))).toBe(true);
});

test("入力の途中は、打席と残りの区間を撮った順に並べ、映像をまたぐ打席は続きとする", () => {
  const match = { ...base, videos, rows: [row(1, ["a", 1], ["a", 3]), row(2, ["a", 5], ["b", 1])] };
  const inputs = {
    "a/pitch-0001": hit,
    "a/pitch-0002": as({ isPitch: false }),
    "a/pitch-0003": hit,
    "a/pitch-0005": hit,
    "b/pitch-0001": hit,
  };
  const list = buildList(match, { a: sheetOf("a", 5), b: sheetOf("b", 2) }, inputs);
  expect(shape(list)).toEqual([
    [
      [1, false, "1,2,3"],
      [null, false, "4"],
      [2, false, "5"],
    ],
    [
      [2, true, "1"],
      [null, false, "2"],
    ],
  ]);
  expect(ballsOf(list)[2]).toMatchObject({ place: 2, outcome: "打球（安打）", type: "ストレート" });
  expect(shape(shownList(list, false, null))[0]?.[0]).toEqual([1, false, "1,3"]);
  expect(shape(shownList(list, false, "a/pitch-0002"))[0]?.[0]).toEqual([1, false, "1,2,3"]);
  expect(shownList(list, true, null)).toEqual(list);
});

test("投球ではないとした球は、打席を数え直す前でも打席から外す", () => {
  const match = { ...base, videos, rows: [row(1, ["a", 1])] };
  const practice = as({ isPitch: true, outcome: "no_batter" });
  const list = buildList(
    match,
    { a: sheetOf("a", 2) },
    { "a/pitch-0001": practice, "a/pitch-0002": as({ isPitch: true }) },
  );
  expect(ballsOf(list).map((b) => [b.state, b.place])).toEqual([
    ["投球練習", null],
    ["結果なし", null],
  ]);
  expect(shape(shownList(list, false, null))).toEqual([[[null, false, "2"]], []]);
});
