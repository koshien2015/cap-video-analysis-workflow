import { z } from "zod";

import { ENGINE_VERSION } from "./contract";

const order = z.number().int().nonnegative();
export const halfSchema = z.enum(["top", "bottom"]);

/** 人が決めた打席の最初の球。order が null なら、打者は決めていない。 */
export const fixSchema = z.strictObject({ pitch: z.string(), order: order.nullable() });

const rowSchema = z.object({
  seq: z.number().int(),
  inning: z.number().int().nullable(),
  half: halfSchema.nullable(),
  batter: z.string().nullable(),
  side: z.string().nullable(),
  result: z.string(),
  status: z.string(),
  note: z.string(),
  order: order.nullable(),
  /** 始まりを人が決めたか */
  pinned: z.boolean(),
  /** count は投げる前のボールとストライク */
  pitches: z.array(z.object({ id: z.string(), count: z.tuple([order, order]).nullable() })),
});

/** Python の cap-engine at-bats が出す、打席の画面の材料。 */
export const atBatSheetSchema = z.object({
  version: z.literal(ENGINE_VERSION),
  game: z.string(),
  /** 読んだときの直しと結び付け。変わっていれば保存しない */
  revision: z.string(),
  links: z.array(
    z.object({
      /** この球から先に当てはめる。空文字は最初から */
      fromPitch: z.string(),
      half: halfSchema,
      inning: z.number().int(),
      scorebookId: z.string(),
      playedOn: z.string(),
      top: z.string(),
      bottom: z.string(),
      atBats: z.array(z.object({ order, inning: z.number().int(), batter: z.string(), result: z.string() })),
    }),
  ),
  /** 同じ試合の映像に結び付けた記録の ID。無ければ空 */
  scorebook: z.string(),
  rows: z.array(rowSchema),
  /** 投球練習を除いた全部の球。どの打席にも入らなかった球もある */
  pitches: z.array(z.object({ id: z.string(), outcome: z.string(), pitchType: z.string() })),
  fixes: z.array(fixSchema),
});

/** Python の cap-engine match が出す、試合と、全部の映像を通した打席。 */
export const matchSheetSchema = z.object({
  version: z.literal(ENGINE_VERSION),
  name: z.string(),
  playedOn: z.string(),
  venue: z.string(),
  /** 撮った順 */
  videos: z.array(z.object({ id: z.string(), analyzed: z.boolean() })).min(1),
  rows: z.array(
    rowSchema.omit({ order: true, pinned: true, pitches: true }).extend({
      pitches: z.array(z.object({ video: z.string(), id: z.string(), count: z.tuple([order, order]).nullable() })),
    }),
  ),
});

const revision = z.string().min(1).max(64);
const fromPitch = z.string().regex(/^(pitch-\d{4})?$/);
export const saveFixesSchema = z.strictObject({ revision, fixes: z.array(fixSchema).max(2000) });
export const linkSchema = z.strictObject({
  revision,
  scorebook: z.string().min(1).max(500),
  half: halfSchema,
  inning: z.number().int().min(1).max(99),
  fromPitch,
});
export const unlinkSchema = z.strictObject({ revision, fromPitch });

export type AtBatSheet = z.infer<typeof atBatSheetSchema>;
export type MatchSheet = z.infer<typeof matchSheetSchema>;
export type MatchRow = MatchSheet["rows"][number];
export type AtBatRow = AtBatSheet["rows"][number];
export type ScorebookLink = AtBatSheet["links"][number];
export type Fix = z.infer<typeof fixSchema>;
export type SaveFixes = z.infer<typeof saveFixesSchema>;
export type LinkRequest = z.infer<typeof linkSchema>;
export type UnlinkRequest = z.infer<typeof unlinkSchema>;
