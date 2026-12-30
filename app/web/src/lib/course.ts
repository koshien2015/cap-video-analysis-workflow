import type { Flight, Pitch } from "../../../shared/analysis";
import { signed } from "./pitches";

export function courseText(p: Pitch): string {
  if (!p.course) return p.bounced ? "ベースの前で床に着いた" : "未読";
  const zone = p.inZone === null ? "ゾーンは不明" : p.inZone ? "ゾーン内" : "ゾーン外";
  const extended = p.extended ? "。読めた位置から少し延ばした値" : "";
  return `左右 ${signed(p.course[0])}m、高さ ${p.course[1].toFixed(2)}m（${zone}）${extended}`;
}

/** 軌道は、コースとして測った所（ベースの上）で止める。その先は捕手側へ抜けた分なので描かない。 */
export function upToPlate(curve: Pitch["curve"], course: Pitch["course"]): Pitch["curve"] {
  if (!curve || !course) return curve;
  const gaps = curve.map(([, x, z]) => Math.hypot(x - course[0], z - course[1]));
  return curve.slice(0, gaps.indexOf(Math.min(...gaps)) + 1);
}

/** リリースから t 秒後の [左右, 奥行き, 高さ]。軌道が見えていない時刻なら null */
export function placeAt(path: Flight["path"], t: number): [number, number, number] | null {
  const after = path.findIndex(([at]) => at >= t);
  const b = path[after];
  if (!b) return null;
  const a = path[after - 1];
  if (!a) return b[0] === t ? [b[1], b[2], b[3]] : null;
  const rate = (t - a[0]) / (b[0] - a[0]);
  const between = (from: number, to: number) => (rate === 1 ? to : from + rate * (to - from));
  return [between(a[1], b[1]), between(a[2], b[2]), between(a[3], b[3])];
}

/** 投げた順に結ぶ組。間にコースの分からない球があれば、続けて投げたように見えるので結ばない。 */
export function linksOf(balls: { key: string; course: Pitch["course"] }[]): [string, string][] {
  return balls.flatMap((ball, i): [string, string][] => {
    const next = balls[i + 1];
    return ball.course && next?.course ? [[ball.key, next.key]] : [];
  });
}
