/** [左右, 奥行き, 高さ]（m）。投手から見て右、ベースの先、上がプラス。ベースの前の辺の中央が原点 */
export type Point3 = [number, number, number];
type Point2 = [number, number];

/** target のまわりを回る視点。 */
export interface View {
  /** 向き（ラジアン）。0 は投手からベースを見る向き */
  yaw: number;
  /** 見下ろす角度（ラジアン） */
  pitch: number;
  distance: number;
  /** 大きいほど望遠 */
  lens: number;
  target: Point3;
}

const middle: Point3 = [0, -4.3, 0.7];
const overPlate: Point3 = [0, 0, 0.8];
/** 最初の視点は先頭のもの */
export const VIEWS: { name: string; view: View }[] = [
  { name: "斜め", view: { yaw: -0.75, pitch: 0.34, distance: 18, lens: 1.85, target: [0, -4.5, 0.4] } },
  { name: "投手から", view: { yaw: 0, pitch: 0.06, distance: 16, lens: 3, target: overPlate } },
  { name: "捕手から", view: { yaw: Math.PI, pitch: 0.06, distance: 6, lens: 1.6, target: overPlate } },
  { name: "横", view: { yaw: -Math.PI / 2, pitch: 0, distance: 30, lens: 2.9, target: middle } },
  { name: "上", view: { yaw: -Math.PI / 2, pitch: Math.PI / 2, distance: 30, lens: 2.9, target: middle } },
];

const TURN = 0.01;
/** これより近い点は、投影すると跳ねるので描かない（m） */
const NEAR = 0.2;

const dot = (a: Point3, b: Point3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const minus = (a: Point3, b: Point3): Point3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];

/** 画面の上で動かした分だけ回す。床の下へは回り込まない。 */
export function turned(view: View, dx: number, dy: number): View {
  return { ...view, yaw: view.yaw + dx * TURN, pitch: Math.min(Math.PI / 2, Math.max(0, view.pitch + dy * TURN)) };
}

export function zoomed(view: View, rate: number): View {
  return { ...view, lens: Math.min(12, Math.max(0.5, view.lens * rate)) };
}

/** 3D の点と線を、幅 width、高さ height の図の上の位置にする。 */
export function projector({ yaw, pitch, distance, lens, target }: View, width: number, height: number) {
  const front: Point3 = [Math.sin(yaw) * Math.cos(pitch), Math.cos(yaw) * Math.cos(pitch), -Math.sin(pitch)];
  const right: Point3 = [Math.cos(yaw), -Math.sin(yaw), 0];
  const down: Point3 = [
    front[1] * right[2] - front[2] * right[1],
    front[2] * right[0] - front[0] * right[2],
    front[0] * right[1] - front[1] * right[0],
  ];
  /** [右, 下, 視点からの奥行き] */
  const seen = (p: Point3): Point3 => {
    const from = minus(p, target);
    return [dot(from, right), dot(from, down), dot(from, front) + distance];
  };
  const place = ([x, y, z]: Point3): Point2 => [
    width / 2 + (x / z) * width * lens,
    height / 2 + (y / z) * width * lens,
  ];
  /** a から b への線が、描ける近さの境目を横切る所 */
  const edge = (a: Point3, b: Point3): Point3 => {
    const rate = (NEAR - a[2]) / (b[2] - a[2]);
    return [a[0] + rate * (b[0] - a[0]), a[1] + rate * (b[1] - a[1]), NEAR];
  };
  return {
    point(p: Point3): Point2 | null {
      const at = seen(p);
      return at[2] < NEAR ? null : place(at);
    },
    /** 視点の後ろへ回る所で切るので、何本かに分かれることがある */
    line(points: Point3[]): Point2[][] {
      const pieces: Point2[][] = [];
      let piece: Point2[] = [];
      const close = () => {
        if (piece.length > 1) pieces.push(piece);
        piece = [];
      };
      points.map(seen).forEach((at, i, all) => {
        const before = all[i - 1];
        const shown = at[2] >= NEAR;
        if (before && before[2] >= NEAR !== shown) piece.push(place(edge(before, at)));
        if (shown) piece.push(place(at));
        else close();
      });
      close();
      return pieces;
    },
  };
}
