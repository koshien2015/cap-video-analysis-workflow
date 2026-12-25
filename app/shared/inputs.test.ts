import { expect, test } from "vitest";

import { EMPTY_INPUT, sameInput, sheetSchema } from "./inputs";
import sample from "./samples/pitches.json";

test("Python が出す見本を読め、版が違えば受け取らない", () => {
  expect(sheetSchema.parse(sample).pitches).toHaveLength(3);
  expect(sheetSchema.safeParse({ ...sample, inputsVersion: 2 }).success).toBe(false);
});

test("どの項目が違っても、違う入力とみなす", () => {
  expect(sameInput(EMPTY_INPUT, { ...EMPTY_INPUT })).toBe(true);
  for (const patch of [
    { isPitch: false },
    { outcome: "x" },
    { pitchType: 0 },
    { memo: "x" },
    { speed: 1 },
    { release: 0 },
  ]) {
    expect(sameInput(EMPTY_INPUT, { ...EMPTY_INPUT, ...patch })).toBe(false);
  }
});
