import { useEffect, useState } from "react";

import type { Game } from "../../../../../shared/contract";
import type { Register } from "../../../../../shared/setup";
import { fetchGames, messageOf, registerGame } from "../../../lib/api";
import { setupHref } from "../../../useRoute";
import { plainPath } from "../../ui/useVideos";

const EMPTY: Register = { game: "", path: "", playedOn: "", venue: "", copyFrom: "" };

/** 動画の名前から、試合の名前の案を作る。フォルダに使えない字は除く。 */
export function nameFrom(path: string): string {
  const file = path.split(/[\\/]/).at(-1) ?? "";
  return file
    .replace(/\.[^.]*$/, "")
    .replace(/[\\/:*?"<>|%#]/g, " ")
    .replace(/^[\s.-]+|[\s.]+$/g, "")
    .slice(0, 60);
}

export function useRegisterVideo() {
  const [form, setForm] = useState(EMPTY);
  /** 名前を自分で直したら、動画を選び直しても書き換えない */
  const [named, setNamed] = useState(false);
  const [games, setGames] = useState<Game[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    let left = false;
    // 前の試合の候補が出せなくても、登録はできる
    fetchGames().then(
      (found) => !left && setGames(found.games.filter((g) => !g.error)),
      () => undefined,
    );
    return () => {
      left = true;
    };
  }, []);

  const change = (patch: Partial<Register>) => setForm((old) => ({ ...old, ...patch }));

  return {
    form,
    games,
    venues: [...new Set(games.map((g) => g.venue).filter(Boolean))],
    error,
    sending,
    ready: form.game.trim() !== "" && plainPath(form.path) !== "" && !sending,
    pick: (path: string) => change({ path, ...(named ? {} : { game: nameFrom(plainPath(path)) }) }),
    setName: (game: string) => {
      setNamed(game !== "");
      change({ game });
    },
    change,
    submit: async () => {
      setSending(true);
      setError(null);
      try {
        const wanted = { ...form, game: form.game.trim(), venue: form.venue.trim(), path: plainPath(form.path) };
        const made = await registerGame(wanted);
        window.location.hash = setupHref(made.game);
      } catch (e) {
        setError(messageOf(e));
        setSending(false);
      }
    },
  };
}
