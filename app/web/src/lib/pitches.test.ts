import { expect, test } from "vitest";

import { dashboard, pitchLike } from "../test-data";
import { courseNote, groupByType, mainPitcher, pitcherLabel, styleOf, typeStyles, typicalZone } from "./pitches";
import { Stats } from "./stats";

const many = (type: string, n: number) => Array.from({ length: n }, () => pitchLike({ type }));

test("球種の色と形は多い順に決め、絞り込んでも変えない。4種目からは灰色で形だけ変える", () => {
  const all = [
    ...many("カーブ", 2),
    ...many("ストレート", 5),
    ...many("フォーク", 3),
    ...many("シンカー", 1),
    ...many("", 9),
  ];
  const styles = typeStyles(all);
  const seen = ["ストレート", "フォーク", "カーブ", "シンカー"].map((t) => styleOf(styles, t));
  expect(seen.map((s) => s.color)).toEqual(["var(--c1)", "var(--c2)", "var(--c3)", "var(--gray)"]);
  expect(new Set(seen.map((s) => s.shape)).size).toBe(4);
  expect(groupByType(many("カーブ", 1), styles)[0]?.style).toBe(styleOf(styles, "カーブ"));
  expect(styleOf(styles, "").label).toBe(Stats.UNTYPED);
});

test("図に出せない球を、理由ごとに数える", () => {
  const pitches = [
    pitchLike({ course: [0, 1], bounced: false }),
    pitchLike({ course: null, bounced: true }),
    pitchLike({ course: null, bounced: false }),
  ];
  expect(courseNote(pitches)).toBe("ベースの前で床に着いた球 1球、コースを読めていない球 1球");
  expect(courseNote(pitches.slice(0, 1))).toBe("");
});

test("ゾーンが分からない球だけなら、枠を出さない", () => {
  expect(typicalZone([pitchLike({ zone: null })])).toBeNull();
  expect(
    typicalZone([pitchLike({ zone: [0.4, 1] }), pitchLike({ zone: null }), pitchLike({ zone: [0.6, 1.2] })]),
  ).toEqual([0.5, 1.1]);
});

test("最初に見せる投手は、相手より自チームを優先する", () => {
  const own = pitchLike({ pitcher: "yamada" });
  const [, other] = dashboard.pitchers;
  if (!other) throw new Error("見本に投手が2人いません");
  expect(mainPitcher(dashboard, [own, ...Array.from({ length: 5 }, () => pitchLike({ pitcher: other.id }))])).toBe(
    "yamada",
  );
  expect(mainPitcher(dashboard, [])).toBe("");
});

test("同じ名前の投手は、試合や ID を添えて見分ける", () => {
  const [first] = dashboard.pitchers;
  if (!first) throw new Error("見本に投手がいません");
  const twins = [
    { ...first, id: "g1_7番", name: "7番" },
    { ...first, id: "g2_7番", name: "7番" },
  ];
  expect(twins.map((p) => pitcherLabel(p, twins))).toEqual(["7番・g1", "7番・g2"]);
  expect(pitcherLabel(first, [first])).toBe(first.name);
});
