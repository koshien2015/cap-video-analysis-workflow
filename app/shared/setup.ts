import { z } from "zod";

import { ENGINE_VERSION } from "./contract";
import { stageSchema } from "./jobs";

/** 画面に対する比率（0〜1）。[左右, 上下] */
const point = z.tuple([z.number(), z.number()]);
/** [左, 上, 幅, 高さ]。比率 */
const rect = z.tuple([z.number(), z.number(), z.number(), z.number()]);
const ends = z.array(point).max(2);

export const pitcherSchema = z.strictObject({
  name: z.string().max(100),
  /** この球から投げている */
  fromPitch: z.string().regex(/^pitch-\d{4}$/),
  /** 試合をまたいで同じ人を指す名前。空なら、この試合だけの投手 */
  person: z.string().max(100),
  team: z.enum(["", "own", "opponent"]),
});

/** 画面で決める設定。config.json のほかの項目には触らない。 */
export const valuesSchema = z.strictObject({
  playedOn: z.string().max(10),
  venue: z.string().max(100),
  activityRoi: rect.nullable(),
  pitcherRoi: rect.nullable(),
  batterRoi: rect.nullable(),
  /** 投手板とベースの前の辺の両端。決めていなければ空 */
  rubber: ends,
  plate: ends,
  pitchers: z.array(pitcherSchema).max(50),
});

export const settingsSchema = z.object({
  version: z.literal(ENGINE_VERSION),
  game: z.string(),
  /** 読んだときの config.json。ほかで変わっていれば保存しない */
  revision: z.string(),
  analyzed: z.boolean(),
  /** 今の設定で解析すると、これから行う工程。済んでいれば空 */
  remaining: z.array(stageSchema),
  values: valuesSchema,
  video: z
    .object({
      path: z.string(),
      name: z.string(),
      found: z.boolean(),
      width: z.number().positive(),
      height: z.number().positive(),
      durationSec: z.number().nonnegative(),
    })
    .nullable(),
  pitches: z.array(z.string()),
  venues: z.array(z.string()),
  people: z.array(z.object({ person: z.string(), name: z.string() })),
  /** 保存すると起きること。無ければ空 */
  notes: z.array(z.string()),
});

export const videosSchema = z.object({
  version: z.literal(ENGINE_VERSION),
  videos: z.array(
    z.object({
      path: z.string(),
      name: z.string(),
      bytes: z.number(),
      /** 更新した時刻（1970年からの秒） */
      modified: z.number(),
      /** 登録済みなら、その試合 */
      game: z.string().nullable(),
    }),
  ),
});

export const registerSchema = z.strictObject({
  game: z.string().min(1).max(60),
  path: z.string().min(1).max(1000),
  playedOn: z.string().max(10),
  venue: z.string().max(100),
  copyFrom: z.string().max(60),
});
/** check なら書かずに、影響だけを返す */
export const saveSettingsSchema = z.strictObject({ revision: z.string(), values: valuesSchema, check: z.boolean() });
export const relocateSchema = z.strictObject({ path: z.string().min(1).max(1000) });

export type Point = z.infer<typeof point>;
export type Rect = z.infer<typeof rect>;
export type Values = z.infer<typeof valuesSchema>;
export type Settings = z.infer<typeof settingsSchema>;
export type GameVideo = NonNullable<Settings["video"]>;
export type Videos = z.infer<typeof videosSchema>;
export type Register = z.infer<typeof registerSchema>;
export type SaveSettings = z.infer<typeof saveSettingsSchema>;
export type PitcherRow = z.infer<typeof pitcherSchema>;
