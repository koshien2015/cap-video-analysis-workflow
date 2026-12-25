import { z } from "zod";

/** Python の cap-engine が出す JSON の形。engine.py の VERSION と一緒に上げる。 */
export const ENGINE_VERSION = "engine/0.4";
export const DEFAULT_PORT = 4310;

const count = z.number().int().nonnegative();

export const nextStepSchema = z.enum(["analyze", "confirm", "pitchers", "results", "atBats", "marks", "cap"]);

export const gameSchema = z.object({
  id: z.string().min(1),
  playedOn: z.string(),
  venue: z.string(),
  analyzed: z.boolean(),
  candidates: count,
  confirmed: count,
  pitches: count,
  results: count,
  targets: count,
  caps: count,
  atBats: count,
  atBatsToCheck: count,
  scorebook: z.boolean(),
  next: nextStepSchema.nullable(),
  error: z.string().nullable(),
});

export const gamesSchema = z.object({
  version: z.literal(ENGINE_VERSION),
  games: z.array(gameSchema),
  dashboard: z.object({ exists: z.boolean(), stale: z.boolean() }),
});

/** 分析画面の作り直し。error は最後の失敗の理由で、次に作り始めると消える。 */
export const buildSchema = z.object({ running: z.boolean(), error: z.string().nullable() });

export const errorSchema = z.object({ error: z.string() });

export type NextStep = z.infer<typeof nextStepSchema>;
export type Game = z.infer<typeof gameSchema>;
export type Games = z.infer<typeof gamesSchema>;
export type Build = z.infer<typeof buildSchema>;
