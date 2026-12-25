import { dashboardSchema, type Dashboard, type Pitch } from "../../shared/analysis";
import sample from "../../shared/samples/dashboard.json";

/** Python が出した見本（g1 はコースあり、g2 は投手板とベースの位置が無い試合）。 */
export const dashboard: Dashboard = dashboardSchema.parse(sample);

export function pitchLike(patch: Partial<Pitch>): Pitch {
  const [first] = dashboard.pitches;
  if (!first) throw new Error("見本に投球がありません");
  return { ...first, ...patch };
}
