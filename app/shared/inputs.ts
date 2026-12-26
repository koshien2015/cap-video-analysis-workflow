import { z } from "zod";

import { ENGINE_VERSION } from "./contract";

/** inputs.sqlite の表の版。inputs.py の VERSION と一緒に上げる。 */
export const INPUTS_VERSION = 7;

const frame = z.number().int().nonnegative();

/** Python の cap-engine pitches が出す、入力の画面の材料。 */
export const sheetSchema = z.object({
  version: z.literal(ENGINE_VERSION),
  inputsVersion: z.literal(INPUTS_VERSION),
  game: z.string(),
  fps: z.number().positive(),
  /** 投手板からベースまで（m）。平均球速に使う */
  distanceM: z.number().positive(),
  /** 数字キーの 1 からの順 */
  outcomes: z.array(z.object({ key: z.string(), label: z.string(), /** 捕手まで届く結果か */ reaches: z.boolean() })),
  /** 並びの番号を保存する */
  pitchTypes: z.array(z.string()),
  /** 球速の下限と上限 */
  speedKmh: z.tuple([z.number(), z.number()]),
  pitches: z.array(
    z.object({
      id: z.string(),
      startFrame: frame,
      /** この手前のコマまで */
      endFrame: frame,
      /** 自動で求めたリリースのコマ */
      release: frame.nullable(),
      /** 自動で求めた捕球のコマ */
      caught: frame.nullable(),
      /** 拡大の中心（画面に対する %） */
      zoom: z.tuple([z.number(), z.number()]),
    }),
  ),
});

/** 1球について人が入れたもの。null と空文字は、まだ入れていない。 */
export const pitchInputSchema = z.strictObject({
  isPitch: z.boolean().nullable(),
  outcome: z.string(),
  pitchType: frame.nullable(),
  memo: z.string().max(500),
  speed: z.number().nullable(),
  /** 直したリリースのコマ */
  release: frame.nullable(),
  /** 直した捕球のコマ。none は「捕球なし」、null なら自動の判定を使う */
  caught: z.union([frame, z.literal("none")]).nullable(),
});

export const pitchInputsSchema = sheetSchema.extend({
  inputs: z.record(z.string(), pitchInputSchema),
  /** 人が読んだ軌道で、床に着いた最初のコマ */
  bounces: z.record(z.string(), frame),
});

/** before は、画面が最後に受け取った内容。ほかで変わっていれば保存しない。 */
export const changeSchema = z.strictObject({ before: pitchInputSchema, after: pitchInputSchema });

export type Sheet = z.infer<typeof sheetSchema>;
export type SheetPitch = Sheet["pitches"][number];
export type PitchInput = z.infer<typeof pitchInputSchema>;
export type PitchInputs = z.infer<typeof pitchInputsSchema>;
export type Change = z.infer<typeof changeSchema>;

export const EMPTY_INPUT: PitchInput = {
  isPitch: null,
  outcome: "",
  pitchType: null,
  memo: "",
  speed: null,
  release: null,
  caught: null,
};

export const sameInput = (a: PitchInput, b: PitchInput) =>
  (Object.keys(EMPTY_INPUT) as (keyof PitchInput)[]).every((key) => a[key] === b[key]);
