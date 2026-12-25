/** dashboard_stats.js の型。アプリ（app/web）が使う。 */
export interface StatPitch {
  pitcher: string;
  game: string;
  type: string;
  side: string;
  inZone: boolean | null;
  swung: boolean | null;
  whiff: boolean;
  ball: boolean | null;
  inPlay: boolean;
  hit: boolean;
}
export interface Filter {
  pitcher?: string;
  game?: string;
  type?: string;
  side?: string;
}
/** [分子, 分母] */
export type Ratio = [number, number];
export interface Summary {
  count: number;
  zone: Ratio;
  whiff: Ratio;
  ball: Ratio;
  hit: Ratio;
}
export const Stats: {
  UNTYPED: string;
  typeOf(pitch: { type: string }): string;
  filterPitches<T extends StatPitch>(pitches: T[], filter: Filter): T[];
  summarize(pitches: StatPitch[]): Summary;
  wilson(a: number, n: number): [number, number] | null;
  median(values: number[]): number;
};
