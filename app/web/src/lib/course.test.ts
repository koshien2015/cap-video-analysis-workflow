import { expect, test } from "vitest";

import { pitchLike } from "../test-data";
import { courseText, linksOf, upToPlate } from "./course";

test("軌道は、測ったコースの所で止める", () => {
  const curve: [number, number, number][] = [[0.3, 0, 1.5], [0.4, 0.1, 1.2], [0.5, 0.2, 1], [0.533, 0.3, 0.9]]; // prettier-ignore
  expect(upToPlate(curve, [0.21, 1.01])?.map(([t]) => t)).toEqual([0.3, 0.4, 0.5]);
  expect(upToPlate(curve, null)).toBe(curve);
  expect(upToPlate(null, [0, 1])).toBeNull();
});

test("間にコースの分からない球があれば、続けて投げたように結ばない", () => {
  const at = (key: string, course: [number, number] | null) => ({ key, course });
  expect(linksOf([at("a", [0, 1]), at("b", [0, 1]), at("c", null), at("d", [0, 1])])).toEqual([["a", "b"]]);
});

test("分からないコースを、値があるように書かない", () => {
  expect(courseText(pitchLike({ course: null, bounced: false }))).toBe("未読");
  expect(courseText(pitchLike({ course: null, bounced: true }))).toContain("床に着いた");
  expect(courseText(pitchLike({ course: [0.1, 0.8], inZone: null, extended: true }))).toContain("延ばした値");
});
