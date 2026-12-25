import { useEffect, useState } from "react";

import type { Match } from "../../../../../shared/contract";
import type { Register } from "../../../../../shared/setup";
import { fetchGames, messageOf, registerGame } from "../../../lib/api";
import { setupHref } from "../../../useRoute";
import { plainPath } from "../../ui/useVideos";

const EMPTY: Register = { match: "", add: false, path: "", playedOn: "", venue: "", copyFrom: "" };

/** 動画の名前から、試合の名前の案を作る。フォルダに使えない字は除く。 */
export function nameFrom(path: string): string {
  const file = path.split(/[\\/]/).at(-1) ?? "";
  return file
    .replace(/\.[^.]*$/, "")
    .replace(/[\\/:*?"<>|%#]/g, " ")
    .replace(/^[\s.-]+|[\s.]+$/g, "")
    .slice(0, 60);
}

/** to を渡すと、その試合に映像を足す。 */
export function useRegisterVideo(to: string | null) {
  const [form, setForm] = useState<Register>({ ...EMPTY, match: to ?? "", add: to !== null });
  /** 名前を自分で直したら、動画を選び直しても書き換えない */
  const [named, setNamed] = useState(false);
  const [matches, setMatches] = useState<Match[]>([]);
  /** 位置を写せる映像 */
  const [sources, setSources] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    let left = false;
    // 前の試合の候補が出せなくても、登録はできる
    fetchGames().then(
      ({ games, matches: known }) => {
        if (left) return;
        const usable = games.filter((g) => !g.error).map((g) => g.id);
        setMatches(known);
        setSources(usable);
        // 同じ試合の映像は、ふつう同じ場所から撮っている
        const last = known.find((m) => m.name === to)?.videos.findLast((id) => usable.includes(id));
        if (last) setForm((old) => ({ ...old, copyFrom: old.copyFrom || last }));
      },
      () => undefined,
    );
    return () => {
      left = true;
    };
  }, [to]);

  const change = (patch: Partial<Register>) => setForm((old) => ({ ...old, ...patch }));

  return {
    form,
    sources: sources.map((id) => {
      const own = matches.find((m) => m.videos.includes(id));
      return { id, label: own && own.name !== id ? `${id}（${own.name}）` : id };
    }),
    venues: [...new Set(matches.map((m) => m.venue).filter(Boolean))],
    error,
    sending,
    ready: form.match.trim() !== "" && plainPath(form.path) !== "" && !sending,
    pick: (path: string) => change({ path, ...(named || form.add ? {} : { match: nameFrom(plainPath(path)) }) }),
    setName: (match: string) => {
      setNamed(match !== "");
      change({ match });
    },
    change,
    submit: async () => {
      setSending(true);
      setError(null);
      try {
        const wanted = { ...form, match: form.match.trim(), venue: form.venue.trim(), path: plainPath(form.path) };
        const made = await registerGame(wanted);
        window.location.hash = setupHref(made.game);
      } catch (e) {
        setError(messageOf(e));
        setSending(false);
      }
    },
  };
}
