import { dashboardSchema, type Dashboard, type Pitch } from "../../shared/analysis";
import type { Joints, Motion } from "../../shared/motion";
import sample from "../../shared/samples/dashboard.json";

/** Python が出した見本（g1 はコースあり、g2 は投手板とベースの位置が無い試合）。 */
export const dashboard: Dashboard = dashboardSchema.parse(sample);

export function pitchLike(patch: Partial<Pitch>): Pitch {
  const [first] = dashboard.pitches;
  if (!first) throw new Error("見本に投球がありません");
  return { ...first, ...patch };
}

const body = (x: number): Joints => Array.from({ length: 17 }, (_, i) => [x + i, 100 + i]);

/** 3コマの動画。2コマ目に打者が写っていない */
export const motion: Motion = {
  burned: false,
  fps: 30,
  start: 100,
  pitcher: [body(10), body(20), body(30)],
  batter: [body(200), null, body(220)],
  cap: [
    { frame: 100, x: 50, y: 60 },
    { frame: 101, x: 55, y: 62 },
    { frame: 102, x: 60, y: 66 },
  ],
  capFrom: "model",
};
