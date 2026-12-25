import type { z } from "zod";

import { dashboardSchema } from "../../../shared/analysis";
import {
  atBatSheetSchema,
  matchSheetSchema,
  type LinkRequest,
  type SaveFixes,
  type UnlinkRequest,
} from "../../../shared/at-bats";
import { capPointsSchema, capsSchema, type CapChange } from "../../../shared/caps";
import { pitchInputSchema, pitchInputsSchema, type Change } from "../../../shared/inputs";
import { jobsSchema, type JobKind } from "../../../shared/jobs";
import { motionSchema } from "../../../shared/motion";
import { settingsSchema, videosSchema, type Register, type SaveSettings } from "../../../shared/setup";
import { buildSchema, errorSchema, gamesSchema, type Match } from "../../../shared/contract";

/** 返事の形が、この画面の版と合わない。 */
export class ShapeError extends Error {}

async function call<T>(path: string, schema: z.ZodType<T>, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (cause) {
    throw new Error("アプリにつながりません。アプリが終わっていたら、起動し直してください", { cause });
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

const send = (method: "POST" | "PUT" | "DELETE", body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
export const saveMatch = (wanted: Match) => call("/api/matches", gamesSchema, send("PUT", wanted));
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
const JOB_PATHS: Record<JobKind, string> = { analyze: "analysis", caps: "cap-track" };
export const startJob = (game: string, kind: JobKind) =>
  call(`${gamePath(game)}/${JOB_PATHS[kind]}`, jobsSchema, { method: "POST" });
/** どちらの仕事も、試合ごとに1つなので同じ所で止める */
export const stopJob = (game: string) => call(`${gamePath(game)}/analysis`, jobsSchema, { method: "DELETE" });

const pitchesPath = (game: string) => `${gamePath(game)}/pitches`;
export const fetchPitchInputs = (game: string) => call(pitchesPath(game), pitchInputsSchema);
export const savePitchInput = (game: string, pitch: string, change: Change) =>
  call(`${pitchesPath(game)}/${encodeURIComponent(pitch)}`, pitchInputSchema, send("PUT", change));

export const fetchMotion = (game: string, pitch: string) =>
  call(`${pitchesPath(game)}/${encodeURIComponent(pitch)}/motion`, motionSchema);

export const fetchMatch = (game: string) => call(`${gamePath(game)}/match`, matchSheetSchema);

const atBatsPath = (game: string) => `${gamePath(game)}/at-bats`;
export const fetchAtBats = (game: string) => call(atBatsPath(game), atBatSheetSchema);
export const saveAtBatFixes = (game: string, wanted: SaveFixes) =>
  call(atBatsPath(game), atBatSheetSchema, send("PUT", wanted));
export const linkScorebook = (game: string, wanted: LinkRequest) =>
  call(`${gamePath(game)}/scorebook`, atBatSheetSchema, send("PUT", wanted));
export const unlinkScorebook = (game: string, wanted: UnlinkRequest) =>
  call(`${gamePath(game)}/scorebook`, atBatSheetSchema, send("DELETE", wanted));

const capsPath = (game: string) => `${gamePath(game)}/caps`;
export const fetchCaps = (game: string) => call(capsPath(game), capsSchema);
export const saveCaps = (game: string, pitch: string, change: CapChange) =>
  call(`${capsPath(game)}/${encodeURIComponent(pitch)}`, capPointsSchema, send("PUT", change));
export const capFrameSrc = (game: string, pitch: string, frame: number) =>
  `/workspace/games/${encodeURIComponent(game)}/cap-frames/${encodeURIComponent(pitch)}/${frame}.jpg`;

export const videoSrc = (game: string, pitch: string) =>
  `/workspace/games/${encodeURIComponent(game)}/pitches/${encodeURIComponent(pitch)}/clip.mp4`;

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
