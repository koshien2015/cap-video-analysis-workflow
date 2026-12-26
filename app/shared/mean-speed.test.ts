import { expect, test } from "vitest";

import { meanSpeed } from "./mean-speed";
import sample from "./samples/mean-speed.json";

test("Python と同じ平均球速を出す", () => {
  expect(sample.map((s) => meanSpeed(s.release, s.caught, s.fps, s.distanceM, [20, 200]))).toEqual(
    sample.map((s) => s.kmh),
  );
});
