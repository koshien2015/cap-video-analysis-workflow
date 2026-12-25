import { useState } from "react";

import type { LinkRequest, MatchRow, MatchSheet } from "../../../../../shared/at-bats";
import { linkScorebook, messageOf, saveAtBatFixes, unlinkScorebook } from "../../../lib/api";
import { agreed, fixesOf, withFix, type Edit } from "./at-bats";

/** 打席の区切りの直しと、スコアブックの結び付け。send は、返ってきた試合を画面に出す。 */
export function useAtBatFixes(
  match: MatchSheet | null,
  send: (request: () => Promise<MatchSheet>) => Promise<MatchSheet>,
) {
  const [failure, setFailure] = useState<string | null>(null);
  /** 1つ前の直し。元に戻すときに使う */
  const [past, setPast] = useState<Edit[][]>([]);

  /** 映像ごとに順に書く。途中で断られても、書けた分は元に戻せるように、その前の直しを返す */
  const apply = async (edits: Edit[]): Promise<Edit[]> => {
    const undo: Edit[] = [];
    if (!match) return undo;
    let now = match;
    setFailure(null);
    try {
      for (const { video, fixes } of edits) {
        const before = fixesOf(now, video);
        const revision = now.videos.find((v) => v.id === video)?.revision ?? "";
        now = await send(() => saveAtBatFixes(video, { revision, fixes }));
        undo.unshift({ video, fixes: before });
      }
    } catch (e) {
      setFailure(messageOf(e));
    }
    return undo;
  };
  const change = async (edits: Edit[]) => {
    const undo = await apply(edits);
    if (undo.length) setPast((old) => [...old, undo]);
  };
  const edit = (video: string, how: (old: Edit["fixes"]) => Edit["fixes"]) =>
    match && void change([{ video, fixes: how(fixesOf(match, video)) }]);
  /** 結び付けを変えると打者の番号の意味が変わるので、その前の直しには戻さない */
  const relink = async (request: () => Promise<MatchSheet>) => {
    setFailure(null);
    try {
      await send(request);
      setPast([]);
      return true;
    } catch (e) {
      setFailure(messageOf(e));
      return false;
    }
  };
  const revisionOf = (video: string) => match?.videos.find((v) => v.id === video)?.revision ?? "";

  return {
    failure,
    begin: (video: string, pitch: string, order: number | null) => edit(video, (old) => withFix(old, { pitch, order })),
    release: (video: string, pitch: string) => edit(video, (old) => old.filter((f) => f.pitch !== pitch)),
    clear: (video: string) => edit(video, () => []),
    agree: (row: MatchRow) => match && void change(agreed(match, row)),
    canUndo: past.length > 0,
    undo: async () => {
      const last = past.at(-1);
      if (!last) return;
      const undone = await apply(last);
      if (undone.length === last.length) setPast((old) => old.slice(0, -1));
    },
    link: (video: string, wanted: Omit<LinkRequest, "revision">) =>
      relink(() => linkScorebook(video, { ...wanted, revision: revisionOf(video) })),
    unlink: (video: string, fromPitch: string) =>
      void relink(() => unlinkScorebook(video, { revision: revisionOf(video), fromPitch })),
    /** 読み直した後は、前の直しに戻さない */
    forget: () => {
      setFailure(null);
      setPast([]);
    },
  };
}

export type AtBatFixes = ReturnType<typeof useAtBatFixes>;
