import { expect, test } from "vitest";

import { gamesSchema } from "./contract";
import sample from "./samples/games.json";

test("Python が出す見本を読める", () => {
  expect(gamesSchema.parse(sample).games.map((g) => g.next)).toEqual([null, "marks", "analyze"]);
});

test("版が違う JSON は受け取らない", () => {
  expect(gamesSchema.safeParse({ ...sample, version: "engine/0.0" }).success).toBe(false);
});
