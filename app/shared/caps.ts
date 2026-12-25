import { z } from "zod";

import { ENGINE_VERSION } from "./contract";
import { INPUTS_VERSION } from "./inputs";

const frame = z.number().int().nonnegative();
/** 元の動画での位置（px）。画素の中心を整数とする */
const at = { frame, x: z.number().min(-1).max(20000), y: z.number().min(-1).max(20000) };

/** Python の cap-engine caps が出す、キャップの画面の材料。 */
export const capSheetSchema = z.object({
  version: z.literal(ENGINE_VERSION),
  inputsVersion: z.literal(INPUTS_VERSION),
  game: z.string(),
  /** 投手板とベースの位置が決まっているか */
  placed: z.boolean(),
  /** 動画が前の場所にあるか */
  video: z.boolean(),
  /** キャップ検出モデルがあるか */
  model: z.boolean(),
  /** 軌道を求めて、画像を切り出してあるか */
  tracked: z.boolean(),
  /** 切り出した範囲の左、上、幅、高さ */
  view: z.tuple([frame, frame, z.number().positive(), z.number().positive()]).nullable(),
  /** 最後の点から先へ、このコマ数までは延ばしてコースにする */
  extend: frame,
  pitches: z.array(
    z.object({
      id: z.string(),
      release: frame.nullable(),
      /** ベースに届くとみなすコマ。ここの位置がコースになる */
      arrival: frame.nullable(),
      /** 画像のあるコマ */
      frames: z.array(frame),
      /** 画像を切り出した後に、リリースが直された */
      moved: z.boolean(),
      /** モデルが求めた位置 */
      auto: z.array(z.object(at)),
    }),
  ),
});

/** 人が読んだ位置。bounced は、床に着いた後のコマ */
export const capPointSchema = z.strictObject({ ...at, bounced: z.boolean() });
export const capPointsSchema = z
  .array(capPointSchema)
  .max(200)
  .refine((points) =>
    points.every((p, i) => {
      const before = points[i - 1];
      return !before || (before.frame < p.frame && (p.bounced || !before.bounced));
    }),
  );
export const capsSchema = capSheetSchema.extend({ read: z.record(z.string(), capPointsSchema) });
export const capChangeSchema = z.strictObject({ before: capPointsSchema, after: capPointsSchema });

export type CapSheet = z.infer<typeof capSheetSchema>;
export type CapPitch = CapSheet["pitches"][number];
export type CapPoint = z.infer<typeof capPointSchema>;
export type Caps = z.infer<typeof capsSchema>;
export type CapChange = z.infer<typeof capChangeSchema>;

export const samePoints = (a: CapPoint[], b: CapPoint[]) =>
  a.length === b.length &&
  a.every((p, i) => {
    const q = b[i];
    return q && p.frame === q.frame && p.x === q.x && p.y === q.y && p.bounced === q.bounced;
  });
