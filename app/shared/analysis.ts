import { z } from "zod";

/** Python の dashboard が出す dashboard.json の形。dashboard.py の VERSION と一緒に上げる。 */
export const DASHBOARD_VERSION = "dashboard/0.7";

const count = z.number().int().nonnegative();
const pair = z.tuple([z.number(), z.number()]);
const ratio = z.tuple([count, count]);
/** 画面上の17点。見えない点は null */
const joints = z.array(pair.nullable());
/** リリースからの秒と、その時の骨格 */
const frame = z.tuple([z.number(), joints]);

const flightSchema = z.object({
  /** [リリースからの秒, 左右, 奥行き, 高さ]（m）。奥行きはベースの前の辺が 0 で、投手側がマイナス */
  path: z.array(z.tuple([z.number(), z.number(), z.number(), z.number()])),
  /** ベースに届く時刻（リリースからの秒） */
  arrival: z.number(),
  /** 捕球のコマから球ごとの速さを決めたか。false なら、どの球も同じ時刻に届くとみなした目安 */
  timed: z.boolean(),
  /** リリースのときの投げる手 [左右, 奥行き, 高さ]。手が見えなければ null。path の始まりまでの間は見えていない */
  release: z.tuple([z.number(), z.number(), z.number()]).nullable(),
});

const pitchSchema = z.object({
  key: z.string(),
  game: z.string(),
  id: z.string(),
  seq: count,
  pitcher: z.string(),
  type: z.string(),
  outcome: z.string(),
  group: z.enum(["strike", "ball", "other"]),
  swung: z.boolean().nullable(),
  whiff: z.boolean(),
  ball: z.boolean().nullable(),
  inPlay: z.boolean(),
  hit: z.boolean(),
  side: z.string(),
  /** ベース上の左右と高さ（m） */
  course: pair.nullable(),
  bounced: z.boolean(),
  extended: z.boolean(),
  zone: pair.nullable(),
  inZone: z.boolean().nullable(),
  form: z.record(z.string(), z.number().nullable()),
  /** [リリースからの秒, 左右, 高さ] */
  curve: z.array(z.tuple([z.number(), z.number(), z.number()])).nullable(),
  /** 徐々に減速するとみなした軌道。奥行きも出すので、3D で見られる */
  flight: flightSchema.nullable(),
  atBat: z.string().nullable(),
  atBatPitch: count.nullable(),
  /** 投げる前のボールとストライク。確かに言えない球は null */
  count: ratio.nullable(),
  /** スピードガンの km/h。測っていない球は null */
  speed: z.number().nullable(),
  /** 映像から求めた、リリースから捕球までの平均の km/h。speed は初速なので、混ぜない */
  meanSpeed: z.number().nullable(),
});

const atBatSchema = z.object({
  key: z.string(),
  game: z.string(),
  seq: count,
  inning: count.nullable(),
  half: z.enum(["top", "bottom"]).nullable(),
  batter: z.string().nullable(),
  side: z.string(),
  result: z.string(),
  status: z.string(),
  note: z.string(),
});

const relationSchema = z.object({
  metric: z.string(),
  verdict: z.enum(["related", "unclear", "few"]),
  count,
  balls: count,
  r: z.number().nullable(),
  p: z.number().nullable(),
  thirds: z.array(ratio),
  games: z.record(z.string(), z.tuple([z.number(), count])),
});

export const dashboardSchema = z.object({
  version: z.literal(DASHBOARD_VERSION),
  /** 映像ごと。match は試合の名前、number はその何本目か */
  games: z.array(
    z.object({ id: z.string(), match: z.string(), number: count, playedOn: z.string(), venue: z.string() }),
  ),
  metrics: z.array(z.object({ key: z.string(), label: z.string(), help: z.string() })),
  pitchers: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      team: z.enum(["", "own", "opponent"]),
      relations: z.array(relationSchema),
      steadiness: z.array(z.object({ type: z.string(), count, spread: z.record(z.string(), z.number().nullable()) })),
    }),
  ),
  atBats: z.array(atBatSchema),
  pitches: z.array(pitchSchema),
  skeletons: z.record(
    z.string(),
    z.object({
      frames: z.array(frame),
      cap: z.array(z.tuple([z.number(), z.number(), z.number()])),
      /** 動画の始まりからリリースまでの秒 */
      clipSec: z.number(),
    }),
  ),
  poses: z.array(z.object({ game: z.string(), pitcher: z.string(), type: z.string(), count, frames: z.array(frame) })),
});

export type Dashboard = z.infer<typeof dashboardSchema>;
export type Pitch = Dashboard["pitches"][number];
export type Flight = z.infer<typeof flightSchema>;
export type AtBat = Dashboard["atBats"][number];
export type Pitcher = Dashboard["pitchers"][number];
export type Relation = Pitcher["relations"][number];
export type Frame = z.infer<typeof frame>;
