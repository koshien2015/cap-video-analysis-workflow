import { useCallback, useEffect, useState } from "react";

import type { PitcherRow, Settings, Values } from "../../../../../shared/setup";
import { fetchSettings, messageOf, relocateVideo, saveSettings } from "../../../lib/api";
import { plainPath } from "../../ui/useVideos";

const FIRST_PITCH = "pitch-0001";
const same = (a: Values, b: Values) => JSON.stringify(a) === JSON.stringify(b);

export function useGameSetup(gameId: string) {
  const [attempt, setAttempt] = useState(0);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [draft, setDraft] = useState<Values | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [failure, setFailure] = useState<string | null>(null);
  /** 保存すると起きること。確かめてもらうまで保存しない */
  const [warnings, setWarnings] = useState<string[]>([]);

  const show = (found: Settings) => {
    setSettings(found);
    setDraft(found.values);
    setWarnings([]);
    setFailure(null);
  };

  useEffect(() => {
    let left = false;
    fetchSettings(gameId).then(
      (found) => {
        if (left) return;
        show(found);
        setError(null);
      },
      (e: unknown) => !left && setError(messageOf(e)),
    );
    return () => {
      left = true;
    };
  }, [gameId, attempt]);

  const dirty = settings !== null && draft !== null && !same(settings.values, draft);
  useEffect(() => {
    if (!dirty) return;
    const stay = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [dirty]);

  /** 解析が終わった後など。設定は変わらないので、直しかけの内容はそのまま残す */
  const refresh = useCallback(async () => {
    try {
      setSettings(await fetchSettings(gameId));
    } catch (e) {
      setError(messageOf(e));
    }
  }, [gameId]);

  const change = (patch: Partial<Values>) => {
    setDraft((old) => old && { ...old, ...patch });
    setState("idle");
    setWarnings([]);
    setFailure(null);
  };

  /** 影響があれば、確かめてもらってから保存する。保存できたら true */
  const save = async (agreed: boolean): Promise<boolean> => {
    if (!settings || !draft || state === "saving") return false;
    setState("saving");
    setFailure(null);
    try {
      const wanted = { revision: settings.revision, values: draft };
      if (!agreed) {
        const { notes } = await saveSettings(gameId, { ...wanted, check: true });
        if (notes.length > 0) {
          setWarnings(notes);
          setState("idle");
          return false;
        }
      }
      show(await saveSettings(gameId, { ...wanted, check: false }));
      setState("saved");
      return true;
    } catch (e) {
      setFailure(messageOf(e));
      setState("idle");
      return false;
    }
  };

  const pitchers = draft?.pitchers ?? [];
  const setPitchers = (rows: PitcherRow[]) => change({ pitchers: rows });

  return {
    settings,
    draft,
    error,
    dirty,
    state,
    failure,
    warnings,
    change,
    save,
    refresh,
    dismiss: () => setWarnings([]),
    reload: () => setAttempt((n) => n + 1),
    /** 動画の場所だけを覚え直す。直しかけの設定はそのまま残す */
    relocate: async (path: string) => {
      setFailure(null);
      try {
        const found = await relocateVideo(gameId, plainPath(path));
        setSettings((old) => old && { ...old, video: found.video });
      } catch (e) {
        setFailure(messageOf(e));
      }
    },
    addPitcher: () => {
      const pitches = settings?.pitches ?? [];
      const free = pitches.find((id) => !pitchers.some((p) => p.fromPitch >= id));
      const fromPitch = pitchers.length === 0 ? (pitches[0] ?? FIRST_PITCH) : (free ?? FIRST_PITCH);
      setPitchers([...pitchers, { name: "", fromPitch, person: "", team: "" }]);
    },
    changePitcher: (at: number, patch: Partial<PitcherRow>) =>
      setPitchers(pitchers.map((p, i) => (i === at ? { ...p, ...patch } : p))),
    removePitcher: (at: number) => setPitchers(pitchers.filter((_, i) => i !== at)),
  };
}

export type SetupModel = ReturnType<typeof useGameSetup>;
