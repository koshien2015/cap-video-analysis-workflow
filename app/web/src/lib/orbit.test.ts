import { expect, test } from "vitest";

import { projector, turned, VIEWS, type Point3 } from "./orbit";

const at = (name: string, p: Point3) => {
  const view = VIEWS.find((v) => v.name === name)?.view;
  const found = view && projector(view, 400, 300).point(p);
  if (!found) throw new Error("見えない位置です");
  return found;
};

test("見ている点は図の中央に来る", () => {
  for (const { view } of VIEWS)
    expect(projector(view, 400, 300).point(view.target)).toEqual([expect.closeTo(200), expect.closeTo(150)]);
});

test("投手からは右が右、捕手からは左右が逆になり、高い所はどちらも上になる", () => {
  expect(at("投手から", [1, 0, 1])[0]).toBeGreaterThan(at("投手から", [-1, 0, 1])[0]);
  expect(at("捕手から", [1, 0, 1])[0]).toBeLessThan(at("捕手から", [-1, 0, 1])[0]);
  for (const name of ["投手から", "捕手から", "横"])
    expect(at(name, [0, -1, 2])[1]).toBeLessThan(at(name, [0, -1, 0])[1]);
});

test("横と上では、投手が左でベースが右になる", () => {
  for (const name of ["横", "上"]) expect(at(name, [0, -9, 0])[0]).toBeLessThan(at(name, [0, 0, 0])[0]);
  expect(at("上", [1, -4, 0])[1]).toBeGreaterThan(at("上", [-1, -4, 0])[1]);
});

test("近い物ほど大きく見える", () => {
  const wide = (y: number) => at("投手から", [0.5, y, 1])[0] - at("投手から", [-0.5, y, 1])[0];
  expect(wide(-6)).toBeGreaterThan(wide(0));
});

test("後ろへ回り込む線は、見える所で切る", () => {
  const view = { yaw: 0, pitch: 0, distance: 5, lens: 1, target: [0, 0, 1] as Point3 };
  const draw = projector(view, 400, 300);
  expect(draw.point([0, -6, 1])).toBeNull();
  expect(draw.line([[0, -8, 0], [0, -7, 0]])).toEqual([]); // prettier-ignore
  const [cut] = draw.line([[0, -8, 0], [0, 0, 0]]); // prettier-ignore
  expect(cut).toHaveLength(2);
  expect(cut?.flat().every(Number.isFinite)).toBe(true);
  // 途中だけ後ろへ回る線は、2本に分ける
  expect(draw.line([[0, 0, 0], [0, -8, 0], [1, 0, 0]])).toHaveLength(2); // prettier-ignore
});

test("回しても、床の下と真上の先へは行かない", () => {
  const [first] = VIEWS;
  if (!first) throw new Error("視点がありません");
  expect(turned(first.view, 0, 10_000).pitch).toBeCloseTo(Math.PI / 2);
  expect(turned(first.view, 0, -10_000).pitch).toBe(0);
  expect(turned(first.view, 50, 0).yaw).not.toBe(first.view.yaw);
});

test("全体を見る視点では、投手板もベースも図に収まる", () => {
  const whole = VIEWS.filter((v) => ["斜め", "横", "上"].includes(v.name));
  expect(whole).toHaveLength(3);
  for (const { name, view } of whole)
    for (const x of [-0.31, 0.31])
      for (const y of [-9.22, 0.43]) {
        const [px, py] = projector(view, 400, 280).point([x, y, 0]) ?? [-1, -1];
        expect(px > 5 && px < 395 && py > 5 && py < 275, `${name} ${x} ${y}: ${px} ${py}`).toBe(true);
      }
});
