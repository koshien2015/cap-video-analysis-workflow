import { useMemo, useSyncExternalStore } from "react";

/** 試合の中の画面。game は映像で、pitch は選んだ球。画面を移っても、選んだ球を引き継ぐ */
const GAME_PAGES = {
  game: "games",
  setup: "setup",
  summary: "summary",
} as const;
export type GamePage = keyof typeof GAME_PAGES;

export type Route =
  | { page: "games" }
  | { page: "register"; match: string | null }
  | { page: "trends" }
  | { page: GamePage; game: string; pitch: string | null; fixing?: true };

export type GameHref = (game: string, pitch?: string | null) => string;
const hrefOf =
  (page: GamePage): GameHref =>
  (game, pitch) =>
    `#/${GAME_PAGES[page]}/${encodeURIComponent(game)}${pitch ? `/${encodeURIComponent(pitch)}` : ""}`;

/** 動画を見て、結果を入れ、打席と軌道を直し、姿勢とコースを見る画面 */
export const gameHref = hrefOf("game");
/** 試合の画面を、軌道の直しから始める */
export const capsHref = (game: string) => `#/caps/${encodeURIComponent(game)}`;
/** 撮影範囲を決めて、解析する画面 */
export const setupHref = hrefOf("setup");
export const summaryHref = hrefOf("summary");

/** match を渡すと、その試合に映像を足す */
export const registerHref = (match?: string) => `#/register${match ? `/${encodeURIComponent(match)}` : ""}`;

/** 選んだ球を URL に残す。球ごとに履歴は増やさず、「戻る」で前の画面へ帰れるようにする */
export const replaceHref = (href: string) => window.location.replace(href);

function decode(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

const PAGES = new Map<string, GamePage>([
  ...(Object.keys(GAME_PAGES) as GamePage[]).map((page): [string, GamePage] => [GAME_PAGES[page], page]),
  // 前の版の画面のブックマーク
  ["inputs", "game"],
  ["at-bats", "game"],
  ["caps", "game"],
]);

export function parseRoute(hash: string): Route {
  const [name = "", game, pitch] = hash.replace(/^#\/?/, "").split("/");
  if (name === "trends") return { page: "trends" };
  if (name === "register") return { page: "register", match: game ? decode(game) : null };
  const page = PAGES.get(name);
  // at-bat-3 のような前の版の場所は、球を選んでいないのと同じにする
  const chosen = pitch && !pitch.startsWith("at-bat-") ? decode(pitch) : null;
  if (!page || !game) return { page: "games" };
  return { page, game: decode(game), pitch: chosen, ...(name === "caps" ? { fixing: true } : {}) };
}

function subscribe(notify: () => void) {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  return useMemo(() => parseRoute(hash), [hash]);
}
