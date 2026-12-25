import type { CapPitch, CapPoint } from "../../../../../shared/caps";

const byFrame = (a: CapPoint, b: CapPoint) => a.frame - b.frame;

/** 床に着いた最初のコマ */
export const bounceOf = (points: CapPoint[]) => points.find((p) => p.bounced)?.frame ?? null;
const bouncedFrom = (points: CapPoint[], from: number | null): CapPoint[] =>
  points.map((p) => ({ ...p, bounced: from !== null && p.frame >= from }));

/** 直し始めるときの点。まだ読んでいない球は、モデルの位置を引き継ぐ。 */
export const startOf = (read: CapPoint[], pitch: CapPitch): CapPoint[] =>
  read.length ? read : pitch.auto.map((p) => ({ ...p, bounced: false }));

export function place(points: CapPoint[], frame: number, x: number, y: number): CapPoint[] {
  const next = [...points.filter((p) => p.frame !== frame), { frame, x, y, bounced: false }].sort(byFrame);
  return bouncedFrom(next, bounceOf(points));
}

export const erase = (points: CapPoint[], frame: number) => points.filter((p) => p.frame !== frame);

/** このコマから先を、床に着いた後とする。もう一度押すと外す。 */
export const toggleBounce = (points: CapPoint[], frame: number) =>
  bouncedFrom(points, bounceOf(points) === frame ? null : frame);

/** このままではコースが決まらない理由。決まるなら null */
export function lackOf(points: CapPoint[], arrival: number | null, extend: number): string | null {
  if (arrival === null) return null;
  const bounce = bounceOf(points);
  if (bounce !== null && bounce <= arrival) return "ベースに届く前に床に着いたので、コースには数えません";
  if (points.length < 2) return "コースには2コマ以上が要ります";
  const [first, last] = [points[0]?.frame ?? 0, points.at(-1)?.frame ?? 0];
  if (first > arrival) return "★より前のコマも要ります";
  if (last + extend < arrival) return "★の近くのコマまで要ります";
  return null;
}
