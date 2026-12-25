import { useEffect, useState } from "react";

import { fetchBuild, fetchGames, messageOf, startBuild } from "../../../lib/api";

const POLL_MS = 1000;
const PAGE = "/workspace/dashboard/index.html";

type Phase = "checking" | "building" | "ready" | "failed";

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function useAnalysis() {
  const [attempt, setAttempt] = useState(0);
  const [phase, setPhase] = useState<Phase>("checking");
  const [error, setError] = useState<string | null>(null);
  /** 見せるページの版。作り直すたびに変え、読み込み直させる。null は見せるものが無い */
  const [page, setPage] = useState<number | null>(null);

  useEffect(() => {
    let left = false;

    async function build() {
      setPhase("building");
      let state = await startBuild();
      while (state.running) {
        await wait(POLL_MS);
        if (left) return;
        state = await fetchBuild();
      }
      if (left) return;
      if (state.error) throw new Error(state.error);
      setPage((old) => (old ?? 0) + 1);
    }

    async function open() {
      const { games, dashboard } = await fetchGames();
      if (left) return;
      if (dashboard.exists) setPage((old) => old ?? 0);
      if (games.length > 0 && (!dashboard.exists || dashboard.stale)) await build();
      if (!left) setPhase("ready");
    }

    open().catch((e: unknown) => {
      if (left) return;
      setError(messageOf(e));
      setPhase("failed");
    });
    return () => {
      left = true;
    };
  }, [attempt]);

  const retry = () => {
    setPhase("checking");
    setError(null);
    setAttempt((n) => n + 1);
  };

  return { phase, error, page, src: page === null ? null : PAGE, retry };
}
