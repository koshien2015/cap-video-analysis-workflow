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
  /** スピードガンの km/h。測っていない球は null */
  speed: number | null;
  /** 映像から求めた、捕球までの平均の km/h。求められない球は null */
  meanSpeed: number | null;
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
export interface Speeds {
  /** [測った球, 全部の球] */
  of: Ratio;
  mean: number | null;
  max: number | null;
}
export const Stats: {
  UNTYPED: string;
  typeOf(pitch: { type: string }): string;
  filterPitches<T extends StatPitch>(pitches: T[], filter: Filter): T[];
  summarize(pitches: StatPitch[]): Summary;
  speeds(pitches: StatPitch[], key?: "speed" | "meanSpeed"): Speeds;
  wilson(a: number, n: number): [number, number] | null;
  median(values: number[]): number;
};
