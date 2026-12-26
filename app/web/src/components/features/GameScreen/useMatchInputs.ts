import { useCallback, useEffect, useState } from "react";

import type { MatchSheet } from "../../../../../shared/at-bats";
import { EMPTY_INPUT, sameInput, type PitchInput, type PitchInputs } from "../../../../../shared/inputs";
import { fetchMatch, fetchPitchInputs, messageOf, savePitchInput } from "../../../lib/api";
import { useAutosave } from "../../../lib/useAutosave";
import { keyOf, type Inputs, type Sheets } from "./list";

/** 続けて入れている間は、打席を数え直さずに待つ */
const SETTLE_MS = 300;

interface Loaded {
  match: MatchSheet;
  sheets: Sheets;
  /** 読めなかった映像と、その理由 */
  broken: Record<string, string>;
}

async function load(game: string): Promise<Loaded> {
  // 開いた映像の分は、試合を読み終わるのを待たずに読み始める
  const own = fetchPitchInputs(game);
  own.catch(() => undefined);
  const match = await fetchMatch(game);
  const sheets: Sheets = {};
  const broken: Record<string, string> = {};
  const read = async (id: string) => {
    try {
      sheets[id] = await (id === game ? own : fetchPitchInputs(id));
    } catch (e) {
      broken[id] = messageOf(e);
    }
  };
  await Promise.all(match.videos.filter((v) => v.analyzed).map((v) => read(v.id)));
  return { match, sheets, broken };
}

const inputsOf = (sheets: Sheets): Inputs =>
  Object.fromEntries(
    Object.entries(sheets).flatMap(([video, { inputs }]: [string, PitchInputs]) =>
      Object.entries(inputs).map(([id, input]) => [keyOf(video, id), input]),
    ),
  );

/** 1試合の全部の映像の入力。保存したら、打席を数え直す。 */
export function useMatchInputs(game: string) {
  /** 同じ試合の別の映像へ移っただけなら、読み直さない */
  const [home, setHome] = useState(game);
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [counting, setCounting] = useState(false);
  /** 打席の直しか、スコアブックの結び付けを書いている間 */
  const [busy, setBusy] = useState(false);
  /** 打席を数え直せなかった理由 */
  const [stale, setStale] = useState<string | null>(null);
  const { values, saving, failure, change, retry, reset } = useAutosave<PitchInput>({
    empty: EMPTY_INPUT,
    same: sameInput,
    save: (key, before, after) => {
      const at = key.lastIndexOf("/");
      return savePitchInput(key.slice(0, at), key.slice(at + 1), { before, after });
    },
  });

  if (home !== game && loaded && !loaded.match.videos.some((v) => v.id === game)) {
    setHome(game);
    setLoaded(null);
  }

  useEffect(() => {
    let left = false;
    load(home).then(
      (found) => {
        if (left) return;
        reset(inputsOf(found.sheets));
        setLoaded(found);
        setError(null);
        setStale(null);
      },
      (e: unknown) => !left && setError(messageOf(e)),
    );
    return () => {
      left = true;
    };
  }, [home, attempt, reset]);

  useEffect(() => {
    // 直しと重なると、古いほうの返事で上書きしかねない。直しが済んでから数え直す
    if (saving !== "saved" || busy) return;
    let left = false;
    const recount = async () => {
      setCounting(true);
      try {
        const match = await fetchMatch(home);
        if (left) return;
        setLoaded((old) => old && { ...old, match });
        setStale(null);
      } catch (e) {
        if (!left) setStale(messageOf(e));
      } finally {
        if (!left) setCounting(false);
      }
    };
    const timer = setTimeout(() => void recount(), SETTLE_MS);
    return () => {
      left = true;
      setCounting(false);
      clearTimeout(timer);
    };
  }, [saving, home, busy]);

  /** 打席の区切りか結び付けを変え、返ってきた試合を出す */
  const send = async (request: () => Promise<MatchSheet>) => {
    setBusy(true);
    try {
      const match = await request();
      setLoaded((old) => old && { ...old, match });
      return match;
    } finally {
      setBusy(false);
    }
  };
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  /** 入力はそのままで、自動で求めた値だけを読み直す */
  const refresh = useCallback(async () => {
    try {
      const { sheets } = await load(home);
      setLoaded((old) => old && { ...old, sheets: { ...old.sheets, ...sheets } });
    } catch (e) {
      setError(messageOf(e));
    }
  }, [home]);
  return {
    loaded,
    error,
    inputs: values,
    saving,
    failure,
    change,
    retry,
    reload,
    refresh,
    counting,
    stale,
    busy,
    send,
  };
}
