import { z } from "zod";

const frame = z.number().int().nonnegative();
/** 17点の画面上の位置（元の動画の px）。見えない点は null */
const joints = z.array(z.tuple([z.number(), z.number()]).nullable()).length(17);

/** 1球の映像に重ねるもの。動画の k 番目のコマが、start + k のコマ。 */
export const motionSchema = z.object({
  /** 前の版が骨格を描き込んだ動画か。描き込んであれば、重ねると二重になる */
  burned: z.boolean(),
  fps: z.number().positive(),
  start: frame,
  /** コマの順。写っていないコマは null */
  pitcher: z.array(joints.nullable()),
  batter: z.array(joints.nullable()),
  /** キャップの位置。画素の中心を整数とする */
  cap: z.array(z.object({ frame, x: z.number(), y: z.number() })),
  /** 位置の出どころ。人の読み取りが1つでもあれば、モデルの位置は使わない */
  capFrom: z.enum(["read", "model"]).nullable(),
});

export type Motion = z.infer<typeof motionSchema>;
export type Joints = z.infer<typeof joints>;
