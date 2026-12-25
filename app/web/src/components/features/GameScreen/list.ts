import type { MatchRow, MatchSheet } from "../../../../../shared/at-bats";
import { EMPTY_INPUT, type PitchInput, type PitchInputs } from "../../../../../shared/inputs";

export type BallState = "未確認" | "結果なし" | "入力済み" | "投球練習" | "投球ではない";

export interface Ball {
  /** 映像と球。保存と分析の結果も、この名前で引く */
  key: string;
  video: string;
  id: string;
  /** 映像の何番目の区間か（4桁） */
  number: string;
  state: BallState;
  /** 結果の名前。無ければ空 */
  outcome: string;
  type: string;
  speed: number | null;
  /** 投げる前のボールとストライク */
  count: [number, number] | null;
  /** 打席の何球目に並ぶか。打席に入っていなければ null */
  place: number | null;
}

export interface Block {
  key: string;
  /** 打席に入っていない球の並びなら null */
  row: MatchRow | null;
  /** 前の映像から続く打席か */
  continued: boolean;
  balls: Ball[];
}

export interface VideoList {
  id: string;
  number: number;
  analyzed: boolean;
  blocks: Block[];
}

export type Sheets = Record<string, PitchInputs>;
export type Inputs = Record<string, PitchInput>;

export const keyOf = (video: string, pitch: string) => `${video}/${pitch}`;
export const inputOf = (inputs: Inputs, key: string) => inputs[key] ?? EMPTY_INPUT;

export function stateOf(input: PitchInput): BallState {
  if (input.isPitch === false) return "投球ではない";
  if (input.outcome === "no_batter") return "投球練習";
  if (input.isPitch === null) return "未確認";
  return input.outcome ? "入力済み" : "結果なし";
}

/** まだすることが残っている球 */
export const isLeft = (ball: Ball) => ball.state === "未確認" || ball.state === "結果なし";
/** ふだんは隠す球 */
export const isAside = (ball: Ball) => ball.state === "投球練習" || ball.state === "投球ではない";

/** 撮った順に、打席と、その間のどの打席でもない区間を並べる。 */
export function buildList(match: MatchSheet, sheets: Sheets, inputs: Inputs): VideoList[] {
  const places = new Map<string, { row: MatchRow; place: number; count: Ball["count"] }>();
  for (const row of match.rows)
    row.pitches.forEach((p, i) => places.set(keyOf(p.video, p.id), { row, place: i + 1, count: p.count }));

  const begun = new Set<number>();
  return match.videos.map(({ id: video, analyzed }, at) => {
    const sheet = sheets[video];
    const balls = (sheet?.pitches ?? []).map((pitch): Ball & { row: MatchRow | null } => {
      const key = keyOf(video, pitch.id);
      const input = inputOf(inputs, key);
      const state = stateOf(input);
      const found = places.get(key);
      const own = {
        key,
        video,
        id: pitch.id,
        number: pitch.id.replace("pitch-", ""),
        state,
        outcome: sheet?.outcomes.find((o) => o.key === input.outcome)?.label ?? "",
        type: input.pitchType === null ? "" : (sheet?.pitchTypes[input.pitchType] ?? ""),
        speed: input.speed,
      };
      // 打席を数え直すまでの間も、今外した球を打席に残さない
      const inside = state === "投球練習" || state === "投球ではない" ? undefined : found;
      return { ...own, count: inside?.count ?? null, place: inside?.place ?? null, row: inside?.row ?? null };
    });

    const blocks: Block[] = [];
    const add = (row: MatchRow | null, own: Ball[]) => {
      const last = blocks.at(-1);
      if (last && last.row === row) return void last.balls.push(...own);
      const continued = row !== null && begun.has(row.seq);
      if (row) begun.add(row.seq);
      blocks.push({ key: `${video} ${row?.seq ?? `外 ${own[0]?.id}`}`, row, continued, balls: own });
    };
    balls.forEach(({ row, ...ball }, i) => {
      // 同じ打席の球に挟まれた区間は、打席を2つに割らない
      const next = balls.slice(i).find((b) => b.row)?.row ?? null;
      const last = blocks.at(-1)?.row ?? null;
      add(row ?? (last !== null && last === next ? last : null), [ball]);
    });
    return { id: video, number: at + 1, analyzed, blocks };
  });
}

/** 今見せる球だけにする。選んでいる球は、投球ではないと決めた直後も消さない。 */
export function shownList(list: VideoList[], all: boolean, selected: string | null): VideoList[] {
  const shown = (ball: Ball) => all || !isAside(ball) || ball.key === selected;
  return list.map((video) => ({
    ...video,
    blocks: video.blocks
      .map((block) => ({ ...block, balls: block.balls.filter(shown) }))
      .filter((block) => block.balls.length > 0),
  }));
}

export const ballsOf = (list: VideoList[]) => list.flatMap((v) => v.blocks.flatMap((b) => b.balls));
