import { useCallback, useEffect, useState } from "react";

import type { Game, NextStep } from "../../../../../shared/contract";
import { fetchGames, messageOf } from "../../../lib/api";
import { atBatsHref, capsHref, inputHref, setupHref } from "../../../useRoute";

const STEPS: Record<NextStep, string> = {
  analyze: "動画を解析する",
  confirm: "投球かどうかを確かめる",
  pitchers: "投手の名前を設定する",
  results: "投球の結果を入力する",
  atBats: "要確認の打席を直す",
  marks: "投手板とベースの位置を設定する",
  cap: "キャップの軌道を求める",
};

/** 進み具合。done は、残りが無いことを色だけに頼らず見せるために使う。 */
export interface Progress {
  text: string;
  done: boolean;
}

export interface GameRow {
  id: string;
  about: string;
  /** 分析を開けるか */
  opens: boolean;
  confirmed: Progress | null;
  results: Progress | null;
  atBats: string;
  caps: Progress | null;
  next: string;
  /** 次にすることができる画面 */
  nextHref: string | null;
  error: string | null;
}

function hrefOf(game: Game): string | null {
  if (game.next === "confirm" || game.next === "results") return inputHref(game.id);
  if (game.next === "atBats") return atBatsHref(game.id);
  if (game.next === "cap") return capsHref(game.id);
  return game.next && setupHref(game.id);
}

const progress = (n: number, of: number): Progress => ({ text: `${n} / ${of}`, done: n >= of });

function atBatsOf(game: Game): string {
  if (!game.atBats) return "—";
  const kind = game.scorebook ? "" : "（仮）";
  return `${game.atBats}${kind}${game.atBatsToCheck ? ` 要確認 ${game.atBatsToCheck}` : ""}`;
}

export function toRow(game: Game): GameRow {
  const shown = game.analyzed && !game.error;
  return {
    id: game.id,
    about: [game.playedOn, game.venue].filter(Boolean).join(" "),
    opens: shown,
    confirmed: shown ? progress(game.confirmed, game.candidates) : null,
    results: shown ? progress(game.results, game.pitches) : null,
    atBats: shown ? atBatsOf(game) : "—",
    caps: shown ? progress(game.caps, game.targets) : null,
    next: game.next ? STEPS[game.next] : "",
    nextHref: hrefOf(game),
    error: game.error,
  };
}

export function useGameList() {
  const [rows, setRows] = useState<GameRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const { games } = await fetchGames();
      setRows(games.map(toRow));
      setError(null);
    } catch (e) {
      setError(messageOf(e));
    }
  }, []);

  useEffect(() => {
    // 別の窓でコマンドを動かして戻ってきたとき、新しい状態にする
    const refresh = () => void reload();
    refresh();
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [reload]);

  return { rows, error, isLoading: rows === null && error === null, reload };
}
