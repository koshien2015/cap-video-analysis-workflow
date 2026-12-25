import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";

import { z } from "zod";

import type { Joints, Motion } from "../shared/motion";
import { readCaps } from "./caps";
import { InputError } from "./inputs";

export const CLIP = "clip.mp4";
/** 骨格を描き込んでいた頃の動画。切り出し直すまでは、これを使う */
const BURNED = "overlay.mp4";
/** Python の cap-auto.csv（モデルが求めた位置） */
const MODEL_POINTS = "cap-auto.csv";
/** これより信頼度の低い点は出さない。Python の描き方とそろえる */
const MIN_SCORE = 0.3;
// prettier-ignore
const NAMES = [
  "nose", "left_eye", "right_eye", "left_ear", "right_ear", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
  "left_wrist", "right_wrist", "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
];

const poseSchema = z.object({
  meta: z.object({ fps: z.number().positive() }),
  frames: z
    .array(
      z.object({
        frame_index: z.number().int().nonnegative(),
        keypoints: z.record(z.string(), z.tuple([z.number().nullable(), z.number().nullable(), z.number()])),
      }),
    )
    .min(1),
});
type Pose = z.infer<typeof poseSchema>;

const round = (n: number) => Math.round(n * 10) / 10;

function jointsOf({ keypoints }: Pose["frames"][number]): Joints | null {
  const found = NAMES.map((name): [number, number] | null => {
    const [x, y, score] = keypoints[name] ?? [null, null, 0];
    return x === null || y === null || score < MIN_SCORE ? null : [round(x), round(y)];
  });
  return found.some((q) => q !== null) ? found : null;
}

const missing = (error: unknown) => error instanceof Error && "code" in error && error.code === "ENOENT";

async function readPose(folder: string, role: string): Promise<Pose> {
  try {
    return poseSchema.parse(JSON.parse(await readFile(path.join(folder, `${role}.pose.json`), "utf8")));
  } catch (error) {
    if (missing(error)) throw new InputError(404, "この球の骨格がありません");
    throw error;
  }
}

async function modelPoints(file: string, pitch: string): Promise<Motion["cap"]> {
  try {
    return (await readFile(file, "utf8"))
      .split(/\r?\n/)
      .map((line) => line.split(","))
      .filter(([id]) => id === pitch)
      .map(([, frame, x, y]) => ({ frame: Number(frame), x: Number(x), y: Number(y) }))
      .sort((a, b) => a.frame - b.frame);
  } catch (error) {
    if (missing(error)) return [];
    throw error;
  }
}

/** その球の動画の名前。どちらも無ければ CLIP */
export function clipName(folder: string): string {
  return !existsSync(path.join(folder, CLIP)) && existsSync(path.join(folder, BURNED)) ? BURNED : CLIP;
}

export async function readMotion(workspace: string, game: string, pitch: string): Promise<Motion> {
  const root = path.join(workspace, "games", game);
  const folder = path.join(root, "pitches", pitch);
  const [pitcher, batter, model] = await Promise.all([
    readPose(folder, "pitcher"),
    readPose(folder, "batter"),
    modelPoints(path.join(root, "reports", MODEL_POINTS), pitch),
  ]);
  const read = (readCaps(workspace, game)[pitch] ?? []).map(({ frame, x, y }) => ({ frame, x, y }));
  const cap = read.length ? read : model;
  return {
    burned: clipName(folder) === BURNED,
    fps: pitcher.meta.fps,
    start: pitcher.frames[0]?.frame_index ?? 0,
    pitcher: pitcher.frames.map(jointsOf),
    batter: batter.frames.map(jointsOf),
    cap,
    capFrom: read.length ? "read" : cap.length ? "model" : null,
  };
}
