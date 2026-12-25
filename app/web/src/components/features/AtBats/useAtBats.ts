import { useEffect, useState } from "react";

import type { AtBatRow, AtBatSheet, Fix, LinkRequest, ScorebookLink } from "../../../../../shared/at-bats";
import { fetchAtBats, linkScorebook, messageOf, saveAtBatFixes, unlinkScorebook } from "../../../lib/api";
import { atBatsHref, replaceHref } from "../../../useRoute";

export const CHECK = "要確認";

/** 打席の最初の球の直しを1つ入れ替える。 */
export const withFix = (fixes: Fix[], fix: Fix): Fix[] =>
  [...fixes.filter((f) => f.pitch !== fix.pitch), fix].sort((a, b) => a.pitch.localeCompare(b.pitch));

/** この球に当てはめる結び付け。無ければ、カウントだけで仮に区切っている */
export const linkOf = (sheet: AtBatSheet, pitch: string): ScorebookLink | null =>
  sheet.links.filter((l) => l.fromPitch <= pitch).at(-1) ?? null;

/** ここから打席を始めるなら、誰が打つか。最初の候補は、その球が今入っている打席の次の打者 */
export function guess(sheet: AtBatSheet, pitch: string): number | null {
  const link = linkOf(sheet, pitch);
  if (!link) return null;
  const now = sheet.rows.find((r) => r.pitches.some((p) => p.id === pitch));
  const before = now ?? sheet.rows.filter((r) => r.pitches.some((p) => p.id < pitch)).at(-1);
  const starts = now?.pitches[0]?.id === pitch;
  const inside = before !== undefined && link.atBats.some((a) => a.order === before.order);
  const wanted = inside && before.order !== null ? before.order + (starts ? 0 : 1) : link.atBats[0]?.order;
  return link.atBats.find((a) => a.order === wanted)?.order ?? link.atBats.at(-1)?.order ?? null;
}

/** 今の区切りで合っていると決めるための直し。この打席と次の打席の、始まりの両方を決める。 */
export function agreed(sheet: AtBatSheet, row: AtBatRow): Fix[] {
  const after = sheet.rows[sheet.rows.indexOf(row) + 1];
  return [row, after].reduce<Fix[]>((fixes, r) => {
    const first = r?.pitches[0];
    return r && first ? withFix(fixes, { pitch: first.id, order: r.order }) : fixes;
  }, sheet.fixes);
}

/** どの打席にも入らなかった球を、投げた順で直前の打席に付ける。最初の打席より前の球は before。 */
export function looseOf(sheet: AtBatSheet): { before: string[]; after: Map<number, string[]> } {
  const inside = new Set(sheet.rows.flatMap((r) => r.pitches.map((p) => p.id)));
  const before: string[] = [];
  const after = new Map<number, string[]>();
  for (const { id } of sheet.pitches) {
    if (inside.has(id)) continue;
    const row = sheet.rows.findLast((r) => r.pitches.some((p) => p.id < id));
    if (row) after.set(row.seq, [...(after.get(row.seq) ?? []), id]);
    else before.push(id);
  }
  return { before, after };
}

export function useAtBats(gameId: string, pitchId: string | null) {
  const [attempt, setAttempt] = useState(0);
  const [sheet, setSheet] = useState<AtBatSheet | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [picked, setPicked] = useState(pitchId);
  /** 1つ前の直し。元に戻すときに使う */
  const [past, setPast] = useState<Fix[][]>([]);

  useEffect(() => {
    let left = false;
    fetchAtBats(gameId).then(
      (found) => {
        if (left) return;
        setSheet(found);
        setPast([]);
        setPicked((old) => (found.pitches.some((p) => p.id === old) ? old : null));
        setError(null);
        setFailure(null);
      },
      (e: unknown) => !left && setError(messageOf(e)),
    );
    return () => {
      left = true;
    };
  }, [gameId, attempt]);

  const send = async (request: Promise<AtBatSheet>): Promise<boolean> => {
    setBusy(true);
    setFailure(null);
    setSaved(false);
    try {
      setSheet(await request);
      setSaved(true);
      return true;
    } catch (e) {
      setFailure(messageOf(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const save = async (fixes: Fix[]) => {
    if (!sheet || busy || !(await send(saveAtBatFixes(gameId, { revision: sheet.revision, fixes })))) return false;
    setPicked(null);
    return true;
  };
  const change = async (fixes: Fix[]) => {
    const before = sheet?.fixes ?? [];
    if (await save(fixes)) setPast((old) => [...old, before]);
  };
  /** 結び付けを変えると打者の番号の意味が変わるので、その前の直しには戻さない */
  const relink = async (request: Promise<AtBatSheet>) => {
    if (!(await send(request))) return false;
    setPast([]);
    setPicked(null);
    return true;
  };

  return {
    sheet,
    error,
    failure,
    busy,
    saved,
    picked,
    toCheck: sheet?.rows.filter((r) => r.status === CHECK).length ?? 0,
    pick: (pitch: string) => {
      setPicked((old) => (old === pitch ? null : pitch));
      replaceHref(atBatsHref(gameId, pitch));
    },
    reload: () => setAttempt((n) => n + 1),
    begin: (pitch: string, order: number | null) => sheet && void change(withFix(sheet.fixes, { pitch, order })),
    release: (pitch: string) => sheet && void change(sheet.fixes.filter((f) => f.pitch !== pitch)),
    agree: (row: AtBatRow) => sheet && void change(agreed(sheet, row)),
    clear: () => void change([]),
    canUndo: past.length > 0,
    undo: async () => {
      const before = past.at(-1);
      if (before && (await save(before))) setPast((old) => old.slice(0, -1));
    },
    link: async (wanted: Omit<LinkRequest, "revision">) =>
      sheet !== null && relink(linkScorebook(gameId, { ...wanted, revision: sheet.revision })),
    unlink: (fromPitch: string) =>
      sheet && void relink(unlinkScorebook(gameId, { revision: sheet.revision, fromPitch })),
  };
}

export type AtBatsModel = ReturnType<typeof useAtBats>;
