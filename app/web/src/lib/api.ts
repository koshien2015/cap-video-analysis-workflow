import type { z } from "zod";

import { dashboardSchema } from "../../../shared/analysis";
import { pitchInputSchema, pitchInputsSchema, type Change } from "../../../shared/inputs";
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

const pitchesPath = (game: string) => `/api/games/${encodeURIComponent(game)}/pitches`;
export const fetchPitchInputs = (game: string) => call(pitchesPath(game), pitchInputsSchema);
export const savePitchInput = (game: string, pitch: string, change: Change) =>
  call(`${pitchesPath(game)}/${encodeURIComponent(pitch)}`, pitchInputSchema, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(change),
  });

export const videoSrc = (game: string, pitch: string) =>
  `/workspace/games/${encodeURIComponent(game)}/pitches/${encodeURIComponent(pitch)}/overlay.mp4`;

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
