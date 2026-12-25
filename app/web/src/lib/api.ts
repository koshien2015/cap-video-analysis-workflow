import type { z } from "zod";

import { dashboardSchema } from "../../../shared/analysis";
import { pitchInputSchema, pitchInputsSchema, type Change } from "../../../shared/inputs";
import { jobsSchema } from "../../../shared/jobs";
import { settingsSchema, videosSchema, type Register, type SaveSettings } from "../../../shared/setup";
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

const send = (method: "POST" | "PUT", body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
const gamePath = (game: string) => `/api/games/${encodeURIComponent(game)}`;
export const fetchVideos = () => call("/api/videos", videosSchema);
export const registerGame = (wanted: Register) => call("/api/games", settingsSchema, send("POST", wanted));
export const relocateVideo = (game: string, path: string) =>
  call(`${gamePath(game)}/video`, settingsSchema, send("PUT", { path }));
export const fetchSettings = (game: string) => call(`${gamePath(game)}/settings`, settingsSchema);
export const saveSettings = (game: string, wanted: SaveSettings) =>
  call(`${gamePath(game)}/settings`, settingsSchema, send("PUT", wanted));
export const frameSrc = (game: string, sec: number) => `${gamePath(game)}/frame?sec=${sec}`;

export const fetchJobs = () => call("/api/jobs", jobsSchema);
export const startAnalysis = (game: string) => call(`${gamePath(game)}/analysis`, jobsSchema, { method: "POST" });
export const stopAnalysis = (game: string) => call(`${gamePath(game)}/analysis`, jobsSchema, { method: "DELETE" });

const pitchesPath = (game: string) => `${gamePath(game)}/pitches`;
export const fetchPitchInputs = (game: string) => call(pitchesPath(game), pitchInputsSchema);
export const savePitchInput = (game: string, pitch: string, change: Change) =>
  call(`${pitchesPath(game)}/${encodeURIComponent(pitch)}`, pitchInputSchema, send("PUT", change));

export const videoSrc = (game: string, pitch: string) =>
  `/workspace/games/${encodeURIComponent(game)}/pitches/${encodeURIComponent(pitch)}/overlay.mp4`;

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
