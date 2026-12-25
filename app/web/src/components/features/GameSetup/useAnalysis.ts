import { useState } from "react";

import { STAGES, useJobs } from "../../../lib/useJobs";
import type { SetupModel } from "./useGameSetup";

export function useAnalysis(gameId: string, model: SetupModel) {
  const { settings, draft, dirty } = model;
  const { jobs, error, start, stop } = useJobs(model.refresh);
  /** 影響を確かめてもらっている保存の後に、解析もするか */
  const [follows, setFollows] = useState(false);
  const job = jobs.find((j) => j.game === gameId && (j.kind === "analyze" || j.state !== "failed")) ?? null;
  const active = job !== null && job.state !== "failed";
  const remaining = settings?.remaining ?? [];
  const placed = Boolean(draft?.pitcherRoi && draft.batterRoi);
  const offered = settings !== null && !active && (dirty || remaining.length > 0 || !settings.analyzed);

  const save = async (agreed: boolean, analyze: boolean) => {
    setFollows(analyze);
    if (dirty && !(await model.save(agreed))) return;
    if (analyze) await start(gameId, "analyze");
  };

  return {
    job,
    error,
    active,
    offered,
    follows,
    remaining: remaining.map((stage) => STAGES[stage]),
    /** 途中まで済んでいれば、続きから動く */
    label: remaining.includes("detect") ? "解析する" : "続きから解析する",
    ready: placed && settings?.video?.found === true,
    hint: active
      ? "解析している間は保存できません"
      : offered && !placed
        ? "投手と打者の範囲を決めると解析できます"
        : offered && draft && !(draft.rubber.length && draft.plate.length)
          ? "投手板とベースの位置も決めると、キャップの軌道も続けて求めます"
          : null,
    submit: (analyze: boolean) => save(false, analyze),
    agree: () => save(true, follows),
    stop: () => stop(gameId),
  };
}

export type AnalysisModel = ReturnType<typeof useAnalysis>;
