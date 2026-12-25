import type { Fix, MatchRow, MatchSheet, ScorebookLink } from "../../../../../shared/at-bats";
import { isAside, keyOf, type Ball } from "./list";

export const CHECK = "要確認";

/** 1本の映像の直しを、これで置き換える */
export interface Edit {
  video: string;
  fixes: Fix[];
}

export const fixesOf = (match: MatchSheet, video: string): Fix[] =>
  match.videos.find((v) => v.id === video)?.fixes ?? [];

/** 打席の最初の球の直しを1つ入れ替える。 */
export const withFix = (fixes: Fix[], fix: Fix): Fix[] =>
  [...fixes.filter((f) => f.pitch !== fix.pitch), fix].sort((a, b) => a.pitch.localeCompare(b.pitch));

/** この球に当てはまる結び付け。無ければ、カウントだけで仮に区切っている。結び付けの無い映像は、前の映像の続きになる */
export function linkOf(match: MatchSheet, video: string, pitch: string): ScorebookLink | null {
  const at = match.videos.findIndex((v) => v.id === video);
  return (
    match.videos
      .slice(0, at + 1)
      .flatMap((v) => v.links.filter((l) => v.id !== video || l.fromPitch <= pitch))
      .at(-1) ?? null
  );
}

/** ここから打席を始めるなら、誰が打つか。最初の候補は、その球が今入っている打席の次の打者 */
export function guess(match: MatchSheet, video: string, pitch: string): number | null {
  const link = linkOf(match, video, pitch);
  if (!link) return null;
  const at = (p: { video: string; id: string }) => match.videos.findIndex((v) => v.id === p.video);
  const place = at({ video, id: pitch });
  const now = match.rows.find((r) => r.pitches.some((p) => p.video === video && p.id === pitch));
  const before =
    now ?? match.rows.findLast((r) => r.pitches.some((p) => at(p) < place || (at(p) === place && p.id < pitch)));
  const [first] = now?.pitches ?? [];
  const starts = first?.video === video && first.id === pitch;
  const inside = before !== undefined && link.atBats.some((a) => a.order === before.order);
  const wanted = inside && before.order !== null ? before.order + (starts ? 0 : 1) : link.atBats[0]?.order;
  return link.atBats.find((a) => a.order === wanted)?.order ?? link.atBats.at(-1)?.order ?? null;
}

/** 今の区切りで合っていると決めるための直し。この打席と次の打席の、始まりの両方を決める。 */
export function agreed(match: MatchSheet, row: MatchRow): Edit[] {
  const edits: Edit[] = [];
  for (const r of [row, match.rows[match.rows.indexOf(row) + 1]]) {
    const first = r?.pitches[0];
    if (!r || !first) continue;
    const fix = { pitch: first.id, order: r.order };
    const same = edits.find((e) => e.video === first.video);
    if (same) same.fixes = withFix(same.fixes, fix);
    else edits.push({ video: first.video, fixes: withFix(fixesOf(match, first.video), fix) });
  }
  return edits;
}

/** 次の打席までに、どの打席か決まらない投球が残っていないか。残っていれば、合っているとは言えない */
export function isSettled(row: MatchRow, balls: Ball[]): boolean {
  const last = row.pitches.at(-1);
  if (!last) return false;
  const rest = balls.slice(balls.findIndex((b) => b.key === keyOf(last.video, last.id)) + 1);
  const next = rest.findIndex((b) => b.place !== null);
  return !rest.slice(0, next < 0 ? undefined : next).some((b) => !isAside(b) && b.state !== "未確認");
}
