import type { z } from "zod";

import { dashboardSchema } from "../../../shared/analysis";
import { buildSchema, errorSchema, gamesSchema } from "../../../shared/contract";

/** 返事の形が、この画面の版と合わない。 */
export class ShapeError extends Error {}

async function call<T>(path: string, schema: z.ZodType<T>, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (cause) {
    throw new Error("アプリにつながりません。黒い窓を閉じていたら、start-app.cmd から開き直してください", { cause });
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const known = errorSchema.safeParse(body);
    throw new Error(known.success ? known.data.error : `読み込めませんでした（${response.status}）`);
  }
  const parsed = schema.safeParse(body);
  if (!parsed.success)
    throw new ShapeError("画面が古くなっています。ページを読み直してください", { cause: parsed.error });
  return parsed.data;
}

export const fetchGames = () => call("/api/games", gamesSchema);
export const fetchDashboard = () => call("/workspace/dashboard/dashboard.json", dashboardSchema);
export const fetchBuild = () => call("/api/dashboard/build", buildSchema);
export const startBuild = () => call("/api/dashboard/build", buildSchema, { method: "POST" });

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
