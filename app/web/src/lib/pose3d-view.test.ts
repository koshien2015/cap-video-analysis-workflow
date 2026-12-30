import { describe, expect, it } from "vitest";

import { View3D } from "../../../../src/cap_game_analysis/pose3d/view_math.js";

const close = (got: number[], want: number[]) => want.forEach((v, i) => expect(got[i]).toBeCloseTo(v, 6));

describe("3Dの視点", () => {
  // x は画像の右、y は下、z はカメラから奥（打者の方向）
  const p: [number, number, number] = [1, 2, 3];
  it("背面はカメラから見たまま", () => close(View3D.turn(p, View3D.VIEWS.back), [1, 2, 3]));
  it("正面は打者から見るので左右が逆になる", () => close(View3D.turn(p, View3D.VIEWS.front), [-1, 2, -3]));
  it("側面は打者の方向が右になる", () => close(View3D.turn(p, View3D.VIEWS.side), [3, 2, -1]));
  it("上面は打者の方向が上になる", () => close(View3D.turn(p, View3D.VIEWS.top), [1, -3, 2]));
  it("回しても長さは変わらない", () => {
    const [x, y, z] = View3D.turn(p, { yaw: 0.7, pitch: -0.4 });
    expect(Math.hypot(x, y, z)).toBeCloseTo(Math.hypot(...p), 6);
  });
});

describe("コマの対応", () => {
  it("映ったコマの時刻から番号を求め、端を越えない", () => {
    const fps = 30000 / 1001;
    for (const k of [0, 1, 70, 179]) expect(View3D.frameAt(k / fps, fps, 180)).toBe(k);
    expect(View3D.frameAt(99, fps, 180)).toBe(179);
  });
  it("止めるときはコマの真ん中の時刻を指すので、隣のコマにならない", () => {
    const fps = 60000 / 1001;
    for (let k = 0; k < 360; k++) expect(Math.floor(View3D.seekTime(k, fps) * fps)).toBe(k);
  });
  it("2球はリリースからの秒でそろえ、FPS が違ってもずれない", () => {
    const a = { first: 100, release: 170, fps: 30, count: 180 };
    const b = { first: 900, release: 1100, fps: 60, count: 360 };
    expect(View3D.paired(70, a, b)).toBe(200);
    expect(View3D.paired(40, a, b)).toBe(140);
    expect(View3D.paired(179, a, b)).toBeNull();
    expect(View3D.paired(70, a, { ...b, release: null })).toBeNull();
  });
});

describe("胴の長さ", () => {
  it("見えたコマの中央値を使い、無ければ null", () => {
    const frame = (n: number) => Array.from({ length: 17 }, (_, j) => (j === 8 ? [0, -n, 0] : [0, 0, 0]));
    expect(View3D.torso([frame(1), null, frame(3), frame(2)], 8)).toBe(2);
    expect(View3D.torso([null], 8)).toBeNull();
  });
});
