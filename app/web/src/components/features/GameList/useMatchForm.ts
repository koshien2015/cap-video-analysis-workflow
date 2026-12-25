import { useState } from "react";

import type { Games, Match } from "../../../../../shared/contract";
import { messageOf, saveMatch } from "../../../lib/api";

/** 1試合の名前、日付、会場と、まとめる映像を直す。 */
export function useMatchForm(match: Match, matches: Match[], onSaved: (games: Games) => void) {
  const [form, setForm] = useState(match);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const change = (patch: Partial<Match>) => setForm((old) => ({ ...old, ...patch }));

  return {
    form,
    error,
    ready: form.name.trim() !== "" && !sending,
    change,
    venues: [...new Set(matches.map((m) => m.venue).filter(Boolean))],
    /** この試合に入れられる映像 */
    others: [...new Set([...match.videos, ...matches.flatMap((m) => m.videos)])].filter(
      (id) => !form.videos.includes(id),
    ),
    add: (id: string) => change({ videos: [...form.videos, id] }),
    remove: (id: string) => change({ videos: form.videos.filter((v) => v !== id) }),
    /** 1つ前の映像と入れ替える */
    raise: (id: string) => {
      const videos = form.videos.filter((v) => v !== id);
      videos.splice(form.videos.indexOf(id) - 1, 0, id);
      change({ videos });
    },
    submit: async () => {
      setSending(true);
      setError(null);
      try {
        onSaved(await saveMatch({ ...form, name: form.name.trim(), venue: form.venue.trim() }));
      } catch (e) {
        setError(messageOf(e));
        setSending(false);
      }
    },
  };
}
