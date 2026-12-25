import { expect, test } from "vitest";

import { settingsSchema } from "../../../../../shared/setup";
import sample from "../../../../../shared/samples/settings.json";
import { grab, isSet, numbersOf, ordered, pointAt, rectOf, SHAPES, withNumber } from "./shapes";

const { values } = settingsSchema.parse(sample);
const [pitcher, , , rubber] = SHAPES;
const SIZE: [number, number] = [1920, 1080];

test("どの向きにドラッグしても、画面の中の範囲になる", () => {
  expect(rectOf(pointAt(0.5, 0.9), pointAt(0.1, 0.6))).toEqual([0.1, 0.6, 0.4, 0.3]);
  expect(rectOf(pointAt(0.8, 0.8), pointAt(1.4, -1))).toEqual([0.8, 0, 0.2, 0.8]);
  expect(rectOf([0.5, 0.5], [0.505, 0.9])).toBeNull();
});

test("両端は2つまで足し、その後は近い方を動かす。左を先にする", () => {
  const first = grab([], [0.4, 0.9], 16 / 9);
  const second = grab(first.ends, [0.2, 0.9], 16 / 9);
  expect([first.index, second.index]).toEqual([0, 1]);
  const ends = ordered(second.ends);
  expect(ends).toEqual([
    [0.2, 0.9],
    [0.4, 0.9],
  ]);
  expect(grab(ends, [0.39, 0.91], 16 / 9)).toEqual({ index: 1, ends: [ends[0], [0.39, 0.91]] });
  expect(grab(ends, [0.21, 0.9], 16 / 9).index).toBe(0);
});

test("数で直せて、はみ出す数と決めていないものは変えない", () => {
  expect(numbersOf(values, pitcher, SIZE).map((n) => n.value)).toEqual([0, 50, 50, 50]);
  expect(withNumber(values, pitcher, SIZE, 2, 40).pitcherRoi).toEqual([0, 0.5, 0.4, 0.5]);
  expect(withNumber(values, pitcher, SIZE, 1, 60)).toBe(values);
  expect(withNumber(values, pitcher, SIZE, 1, Number.NaN)).toBe(values);
  const moved = withNumber(values, rubber, SIZE, 2, 960).rubber;
  expect(moved).toEqual([values.rubber[0], [0.5, values.rubber[1]?.[1]]]);
  expect(withNumber(values, rubber, SIZE, 3, 2000)).toBe(values);
  const empty = { ...values, rubber: [] };
  expect(isSet(empty, rubber)).toBe(false);
  expect(numbersOf(empty, rubber, SIZE).every((n) => n.value === null)).toBe(true);
  expect(withNumber(empty, rubber, SIZE, 0, 5)).toBe(empty);
});
