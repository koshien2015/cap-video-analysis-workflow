import { useCallback, useEffect, useState } from "react";

import { samePoints, type CapPitch, type CapPoint, type CapSheet } from "../../../../../shared/caps";
import { fetchCaps, messageOf, saveCaps } from "../../../lib/api";
import { useAutosave } from "../../../lib/useAutosave";
import { useJobs } from "../../../lib/useJobs";
import { keyOf } from "./list";

const NONE: CapPoint[] = [];

/**
 * キャップの位置の読み取り。直している間だけ、見ている映像の分を読む。
 * version が変わったら（投球かどうかを直した後など）読み直す。
 */
export function useCaps(video: string | null, on: boolean, version: unknown, onTracked: () => void) {
  const [sheets, setSheets] = useState<Record<string, CapSheet>>({});
  const [error, setError] = useState<string | null>(null);
  const { values, saving, failure, change, retry, reset, mark, merge } = useAutosave<CapPoint[]>({
    empty: NONE,
    same: samePoints,
    save: (key, before, after) => {
      const at = key.lastIndexOf("/");
      return saveCaps(key.slice(0, at), key.slice(at + 1), { before, after });
    },
  });

  const load = useCallback(
    async (game: string) => {
      const since = mark();
      try {
        const { read, ...sheet } = await fetchCaps(game);
        merge(Object.fromEntries(sheet.pitches.map((p) => [keyOf(game, p.id), read[p.id] ?? NONE])), since);
        setSheets((old) => ({ ...old, [game]: sheet }));
        setError(null);
      } catch (e) {
        setError(messageOf(e));
      }
    },
    [mark, merge],
  );
  useEffect(() => {
    // 読み終わってから状態を変えるので、描き直しは続かない
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (on && video) void load(video);
  }, [on, video, version, load]);

  const {
    jobs,
    error: jobError,
    start,
    stop,
  } = useJobs(
    useCallback(async () => {
      if (on && video) await load(video);
      onTracked();
    }, [on, video, load, onTracked]),
  );
  const job = jobs.find((j) => j.game === video && (j.kind === "caps" || j.state !== "failed")) ?? null;

  const sheet = (video && sheets[video]) || null;
  const isLeft = (p: CapPitch) => !values[keyOf(video ?? "", p.id)]?.length && !p.auto.length;
  return {
    sheet,
    error,
    saving,
    failure,
    retry,
    reload: () => {
      reset({});
      if (video) void load(video);
    },
    /** この映像の、位置がまだ決まっていない球 */
    left: sheet?.pitches.filter(isLeft).map((p) => p.id) ?? [],
    readOf: (key: string) => values[key] ?? NONE,
    change,
    job,
    jobError,
    active: job !== null && job.state !== "failed",
    track: () => video && void start(video, "caps"),
    stop: () => video && void stop(video),
  };
}

export type CapsModel = ReturnType<typeof useCaps>;
