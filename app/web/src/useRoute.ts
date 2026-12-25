import { useMemo, useSyncExternalStore } from "react";

export type Route =
  | { page: "games" }
  | { page: "register"; match: string | null }
  | { page: "setup"; game: string }
  | { page: "atBats"; game: string }
  | { page: "caps"; game: string; pitch: string | null }
  | { page: "inputs"; game: string; pitch: string | null }
  | { page: "game"; game: string; pitch: string | null; atBat: number | null }
  | { page: "trends" };

export const gameHref = (game: string, pitch?: string) =>
  `#/games/${encodeURIComponent(game)}${pitch ? `/${encodeURIComponent(pitch)}` : ""}`;

export const atBatHref = (game: string, seq: number) => gameHref(game, `at-bat-${seq}`);

export const inputHref = (game: string, pitch?: string) =>
  `#/inputs/${encodeURIComponent(game)}${pitch ? `/${encodeURIComponent(pitch)}` : ""}`;

export const atBatsHref = (game: string) => `#/at-bats/${encodeURIComponent(game)}`;
export const capsHref = (game: string, pitch?: string) =>
  `#/caps/${encodeURIComponent(game)}${pitch ? `/${encodeURIComponent(pitch)}` : ""}`;

/** match を渡すと、その試合に映像を足す */
export const registerHref = (match?: string) => `#/register${match ? `/${encodeURIComponent(match)}` : ""}`;
export const setupHref = (game: string) => `#/setup/${encodeURIComponent(game)}`;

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
  if (page === "register") return { page: "register", match: game ? decode(game) : null };
  if (page === "setup" && game) return { page: "setup", game: decode(game) };
  if (page === "at-bats" && game) return { page: "atBats", game: decode(game) };
  if (page === "caps" && game) return { page: "caps", game: decode(game), pitch: pitch ? decode(pitch) : null };
  if (page === "inputs" && game) return { page: "inputs", game: decode(game), pitch: pitch ? decode(pitch) : null };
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
