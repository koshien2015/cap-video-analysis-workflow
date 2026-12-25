import { expect, test } from "vitest";

import type { CapPoint } from "../../../../../shared/caps";
import { bounceOf, erase, lackOf, place, startOf, toggleBounce } from "./points";

const at = (frame: number, bounced = false): CapPoint => ({ frame, x: 1, y: 2, bounced });
const pitch = { id: "p", release: 0, arrival: 15, frames: [], moved: false, auto: [{ frame: 9, x: 3, y: 4 }] };

test("コマの順に並べ、床に着いた後のコマには自動で印を付ける", () => {
  let points = place(place([], 14, 1, 2), 10, 1, 2);
  expect(points.map((p) => p.frame)).toEqual([10, 14]);
  points = place(toggleBounce(points, 14), 16, 1, 2);
  expect(points.map((p) => p.bounced)).toEqual([false, true, true]);
  expect(place(points, 14, 9, 9)[1]).toEqual({ frame: 14, x: 9, y: 9, bounced: true });
  expect(bounceOf(erase(points, 14))).toBe(16);
  expect(bounceOf(toggleBounce(points, 14))).toBeNull();
});

test("まだ読んでいない球は、モデルの位置から直し始める", () => {
  expect(startOf([], pitch)).toEqual([{ frame: 9, x: 3, y: 4, bounced: false }]);
  expect(startOf([at(5)], pitch)).toEqual([at(5)]);
});

test("コースが決まらない理由を出す", () => {
  expect(lackOf([at(10)], 15, 2)).toContain("2コマ以上");
  expect(lackOf([at(8), at(12)], 15, 2)).toContain("近くのコマまで");
  expect(lackOf([at(16), at(17)], 15, 2)).toContain("より前");
  expect(lackOf([at(10), at(14, true)], 15, 2)).toContain("床に着いた");
  expect(lackOf([at(10), at(13)], 15, 2)).toBeNull();
  expect(lackOf([], null, 2)).toBeNull();
});
