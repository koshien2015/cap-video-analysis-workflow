import type { Point, Rect, Values } from "../../../../../shared/setup";

/** 画面の上で決めるもの。範囲はドラッグ、両端は2か所を押す。 */
export const SHAPES = [
  {
    key: "pitcherRoi",
    kind: "rect",
    label: "投手の範囲",
    color: "#ff8c00",
    help: "投手が投げるときの足元を、すべて囲む。左右の立ち位置の違いも含めて広めに",
  },
  {
    key: "batterRoi",
    kind: "rect",
    label: "打者の範囲",
    color: "#00c8ff",
    help: "左右の打者の足元を囲む。奥にいる審判の足元は入れない",
  },
  {
    key: "activityRoi",
    kind: "rect",
    label: "動きを見る範囲",
    color: "#00c800",
    help: "投手が脚を上げる所を囲む。打者や捕手、得点表示は外す。決めなければ画面全体",
  },
  {
    key: "rubber",
    kind: "ends",
    label: "投手板",
    color: "#ff4fa3",
    help: "投手板（テープ）の左の端と右の端を押す",
  },
  {
    key: "plate",
    kind: "ends",
    label: "ベースの前の辺",
    color: "#ffe600",
    help: "ホームベースの、投手側の辺の左の端と右の端を押す",
  },
] as const;

export type Shape = (typeof SHAPES)[number];
export type ShapeKey = Shape["key"];

/** これより小さいドラッグは、押し間違いとみなす（画面に対する比率） */
const SMALLEST = 0.01;

const clamp = (v: number) => Math.min(1, Math.max(0, v));
const round = (v: number) => Math.round(v * 10000) / 10000;
const tenth = (v: number) => Math.round(v * 10) / 10;

export const pointAt = (x: number, y: number): Point => [round(clamp(x)), round(clamp(y))];

export function rectOf(a: Point, b: Point): Rect | null {
  const [x, y] = [Math.min(a[0], b[0]), Math.min(a[1], b[1])];
  const [w, h] = [round(Math.max(a[0], b[0]) - x), round(Math.max(a[1], b[1]) - y)];
  return w < SMALLEST || h < SMALLEST ? null : [x, y, w, h];
}

/** 2つ決まるまでは足し、その後は近い方の端を動かす。返すのは、動かす端の番号と新しい両端。 */
export function grab(ends: Point[], at: Point, aspect: number): { index: number; ends: Point[] } {
  if (ends.length < 2) return { index: ends.length, ends: [...ends, at] };
  const far = ends.map(([x, y]) => Math.hypot((x - at[0]) * aspect, y - at[1]));
  const index = (far[1] ?? 0) < (far[0] ?? 0) ? 1 : 0;
  return { index, ends: ends.with(index, at) };
}

/** 左の端を先にする。 */
export const ordered = (ends: Point[]): Point[] => ends.toSorted((a, b) => a[0] - b[0]);

export const isSet = (values: Values, shape: Shape) =>
  shape.kind === "rect" ? values[shape.key] !== null : values[shape.key].length === 2;

/** 数で直すときの欄。範囲は画面に対する%、両端は画素。 */
export function numbersOf(values: Values, shape: Shape, size: [number, number]) {
  if (shape.kind === "rect") {
    const rect = values[shape.key];
    return ["左", "上", "幅", "高さ"].map((name, i) => ({
      name: `${name}（%）`,
      value: rect ? round((rect[i] ?? 0) * 100) : null,
      step: 0.5,
    }));
  }
  return ["左の端", "右の端"].flatMap((end, i) =>
    ["横", "縦"].map((name, axis) => {
      const at = values[shape.key][i]?.[axis];
      return { name: `${end}の${name}（px）`, value: at === undefined ? null : tenth(at * (size[axis] ?? 1)), step: 1 };
    }),
  );
}

/** 欄の数を1つ変えた値。画面からはみ出す数や、まだ決めていないものは変えない。 */
export function withNumber(values: Values, shape: Shape, size: [number, number], at: number, n: number): Values {
  if (!Number.isFinite(n) || !isSet(values, shape)) return values;
  if (shape.kind === "rect") {
    const [x = 0, y = 0, w = 0, h = 0] = (values[shape.key] ?? []).map((v, i) => (i === at ? round(n / 100) : v));
    const inside = x >= 0 && y >= 0 && w >= SMALLEST && h >= SMALLEST && x + w <= 1.0001 && y + h <= 1.0001;
    return inside ? { ...values, [shape.key]: [x, y, w, h] } : values;
  }
  const [end, axis] = [Math.floor(at / 2), at % 2];
  const v = n / (size[axis] ?? 1);
  if (v < 0 || v > 1) return values;
  const ends = values[shape.key].map((p, i): Point => (i !== end ? p : axis ? [p[0], round(v)] : [round(v), p[1]]));
  return { ...values, [shape.key]: ends };
}
