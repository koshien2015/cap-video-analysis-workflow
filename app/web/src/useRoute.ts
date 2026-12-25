import { useMemo, useSyncExternalStore } from "react";

export type Route =
  { page: "games" } | { page: "game"; game: string; pitch: string | null; atBat: number | null } | { page: "trends" };

export const gameHref = (game: string, pitch?: string) =>
  `#/games/${encodeURIComponent(game)}${pitch ? `/${encodeURIComponent(pitch)}` : ""}`;

export const atBatHref = (game: string, seq: number) => gameHref(game, `at-bat-${seq}`);

function decode(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

export function parseRoute(hash: string): Route {
  const [page, game, pitch] = hash.replace(/^#\/?/, "").split("/");
  if (page === "trends") return { page: "trends" };
  if (page === "games" && game) {
    const atBat = /^at-bat-(\d+)$/.exec(pitch ?? "")?.[1];
    if (atBat) return { page: "game", game: decode(game), pitch: null, atBat: Number(atBat) };
    return { page: "game", game: decode(game), pitch: pitch ? decode(pitch) : null, atBat: null };
  }
  return { page: "games" };
}

function subscribe(notify: () => void) {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  return useMemo(() => parseRoute(hash), [hash]);
}
