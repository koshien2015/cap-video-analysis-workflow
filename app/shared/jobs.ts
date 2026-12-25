import { z } from "zod";

export const stageSchema = z.enum(["detect", "pose", "verify", "render"]);

/** cap-engine の analyze と track-caps が標準出力に書く1行。 */
export const progressSchema = z.object({
  stage: z.enum([...stageSchema.options, "cap"]),
  done: z.number().int().nonnegative(),
  total: z.number().int().nonnegative(),
});

/** caps は、キャップの軌道を求める仕事 */
export const jobKindSchema = z.enum(["analyze", "caps"]);

/** 時間のかかる仕事。終わったものと止めたものは一覧から消え、失敗したものだけが残る。 */
export const jobSchema = z.object({
  game: z.string(),
  kind: jobKindSchema,
  state: z.enum(["waiting", "running", "failed"]),
  progress: progressSchema.nullable(),
  error: z.string().nullable(),
  /** 記録の終わりの方 */
  log: z.array(z.string()),
});
export const jobsSchema = z.object({ jobs: z.array(jobSchema) });

export type Stage = z.infer<typeof stageSchema>;
export type Progress = z.infer<typeof progressSchema>;
export type JobKind = z.infer<typeof jobKindSchema>;
export type Job = z.infer<typeof jobSchema>;
