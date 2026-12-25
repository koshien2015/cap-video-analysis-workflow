import type { AtBat, Dashboard, Pitch, Pitcher } from "../../../shared/analysis";
import { Stats } from "./stats";

export type Shape = "circle" | "diamond" | "triangle" | "square" | "cross";
export interface MarkStyle {
  label: string;
  color: string;
  shape: Shape;
}

const SHAPES: Shape[] = ["circle", "diamond", "triangle", "square", "cross"];
/** 4種目からは灰色にする。これより増やすと、色覚によっては見分けられない */
const COLORS = ["var(--c1)", "var(--c2)", "var(--c3)"];
const GRAY = "var(--gray)";

/** 球種の色と形。全試合の多い順に決め、絞り込んでも変えない。 */
export function typeStyles(pitches: Pitch[]): Map<string, MarkStyle> {
  const tally = new Map<string, number>();
  for (const p of pitches) if (p.type) tally.set(p.type, (tally.get(p.type) ?? 0) + 1);
  const types = [...tally].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([t]) => t);
  const styles = new Map(
    types.map((label, i) => [
      label,
      { label, color: COLORS[i] ?? GRAY, shape: SHAPES[Math.min(i, SHAPES.length - 1)] ?? "cross" },
    ]),
  );
  return styles.set(Stats.UNTYPED, { label: Stats.UNTYPED, color: GRAY, shape: "circle" });
}

export const GROUP_STYLES: Record<Pitch["group"], MarkStyle> = {
  strike: { label: "ストライク系（空振り・ファウル・打球を含む）", color: "var(--c1)", shape: "square" },
  ball: { label: "ボール・死球", color: "var(--c2)", shape: "circle" },
  other: { label: "結果が分からない", color: GRAY, shape: "triangle" },
};

export const styleOf = (styles: Map<string, MarkStyle>, type: string): MarkStyle =>
  styles.get(type || Stats.UNTYPED) ?? { label: type, color: GRAY, shape: "cross" };

export function groupByType(pitches: Pitch[], styles: Map<string, MarkStyle>) {
  return [...styles.values()]
    .map((style) => ({ style, pitches: pitches.filter((p) => Stats.typeOf(p) === style.label) }))
    .filter((g) => g.pitches.length > 0);
}

export type TypeGroup = ReturnType<typeof groupByType>[number];

/** 写っている球の、ゾーンの目安の中央値。 */
export function typicalZone(pitches: Pitch[]): [number, number] | null {
  const zones = pitches.flatMap((p) => (p.zone ? [p.zone] : []));
  if (!zones.length) return null;
  return [Stats.median(zones.map((z) => z[0])), Stats.median(zones.map((z) => z[1]))];
}

/** 同じ名前の投手がいれば、見分けられる名前にする。 */
export function pitcherLabel(pitcher: Pitcher, all: Pitcher[]): string {
  if (all.filter((p) => p.name === pitcher.name).length < 2) return pitcher.name;
  const suffix = `_${pitcher.name}`;
  return `${pitcher.name}・${pitcher.id.endsWith(suffix) ? pitcher.id.slice(0, -suffix.length) : pitcher.id}`;
}

export const HALVES = { top: "表", bottom: "裏" };
export const batterLabel = (atBat: AtBat) => atBat.batter ?? `${atBat.seq}人目`;

/** 図に出せない球の数。黙って減らさずに知らせる。 */
export function courseNote(pitches: Pitch[]): string {
  const bounced = pitches.filter((p) => p.bounced).length;
  const unread = pitches.filter((p) => !p.course && !p.bounced).length;
  return [bounced > 0 && `ベースの前で床に着いた球 ${bounced}球`, unread > 0 && `コースを読めていない球 ${unread}球`]
    .filter(Boolean)
    .join("、");
}

export const pitchTitle = (p: Pitch) => [Stats.typeOf(p), p.outcome || "結果未入力"].join("｜");

export const signed = (value: number, digits = 2) => `${value < 0 ? "−" : "+"}${Math.abs(value).toFixed(digits)}`;

export const METRIC_UNITS: Record<string, string> = {
  foot_x: "m",
  hip_x: "m",
  lean: "度",
  shoulder_tilt: "胴長比",
  arm_height: "胴長比",
  head_travel: "胴長比",
};
export const metricDigits = (key: string) => (key === "lean" ? 1 : 2);

/** その範囲で一番多く投げている投手。自チームがいれば、その中から選ぶ。 */
export function mainPitcher(data: Dashboard, pitches: Pitch[]): string {
  const count = (id: string) => pitches.filter((p) => p.pitcher === id).length;
  const shown = data.pitchers.filter((p) => count(p.id) > 0);
  const own = shown.filter((p) => p.team !== "opponent");
  return (own.length ? own : shown).sort((a, b) => count(b.id) - count(a.id))[0]?.id ?? "";
}
