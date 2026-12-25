import { useCallback, useEffect, useState } from "react";

import type { Dashboard } from "../../../../../shared/analysis";
import { fetchBuild, fetchDashboard, fetchGames, messageOf, ShapeError, startBuild } from "../../../lib/api";

const POLL_MS = 1000;
/** 作っている間に直されたら、もう1回だけ作る */
const TURNS = 2;

type Phase = "checking" | "building" | "ready" | "failed";

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** 作り直す前の結果。アプリを更新した直後は形が違うことがあり、その時は無いものとして扱う。 */
async function previous(): Promise<Dashboard | null> {
  try {
    return await fetchDashboard();
  } catch (e) {
    if (e instanceof ShapeError) return null;
    throw e;
  }
}

/** 分析のデータ。もとになる入力や設定が変わっていれば、作り直してから読み直す。 */
export function useDashboardData() {
  const [attempt, setAttempt] = useState(0);
  const [phase, setPhase] = useState<Phase>("checking");
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<Dashboard | null>(null);

  useEffect(() => {
    let left = false;

    async function open() {
      const { games, dashboard } = await fetchGames();
      const fresh = dashboard.exists && !dashboard.stale;
      const old = dashboard.exists ? await (fresh ? fetchDashboard() : previous()) : null;
      if (left) return;
      if (old) setData(old);
      if (!fresh && games.length > 0) {
        setPhase("building");
        for (let turn = 0; turn < TURNS; turn += 1) {
          let build = await startBuild();
          while (build.running) {
            await wait(POLL_MS);
            if (left) return;
            build = await fetchBuild();
          }
          if (build.error) throw new Error(build.error);
          if (!(await fetchGames()).dashboard.stale || left) break;
        }
        const next = await fetchDashboard();
        if (left) return;
        setData(next);
      }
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

  const retry = useCallback(() => {
    setPhase("checking");
    setError(null);
    setAttempt((n) => n + 1);
  }, []);

  return { phase, error, data, retry };
}
