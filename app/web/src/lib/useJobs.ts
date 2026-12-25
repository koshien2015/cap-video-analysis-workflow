import { useCallback, useEffect, useRef, useState } from "react";

import type { Job, JobKind, Stage } from "../../../shared/jobs";
import { fetchJobs, messageOf, startJob, stopJob } from "./api";

const POLL_MS = 1000;

export const STAGES: Record<Stage, string> = {
  detect: "投球を探す",
  pose: "姿勢の推定",
  verify: "投球の判定",
  render: "動画の切り出し",
  cap: "キャップの軌道",
};

const NAMES: Record<JobKind, string> = { analyze: "解析", caps: "キャップの軌道" };

export function jobText({ kind, state, progress }: Job): string {
  if (state === "failed") return `${NAMES[kind]}に失敗しました`;
  if (state === "waiting") return `${NAMES[kind]}の順番待ち`;
  const doing = kind === "caps" ? "キャップの軌道を求めています" : "解析中";
  if (!progress) return doing;
  const percent = progress.total ? Math.floor((progress.done / progress.total) * 100) : 0;
  return kind === "caps" ? `${doing} ${percent}%` : `${doing} ${STAGES[progress.stage]} ${percent}%`;
}

const isActive = (job: Job) => job.state !== "failed";
const names = (jobs: Job[]) => jobs.filter(isActive).map((j) => j.game);

/** 時間のかかる仕事。動いている間は1秒ごとに見直し、どれかが終わるか止まるか失敗したら onChange を呼ぶ。 */
export function useJobs(onChange: () => Promise<void>) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState<string | null>(null);
  const active = useRef<string[]>([]);

  const follow = useCallback(
    async (request: Promise<{ jobs: Job[] }>) => {
      try {
        const found = (await request).jobs;
        const now = names(found);
        const left = active.current.some((game) => !now.includes(game));
        active.current = now;
        if (left) await onChange();
        setJobs(found);
        setError(null);
      } catch (e) {
        setError(messageOf(e));
      }
    },
    [onChange],
  );

  useEffect(() => {
    const look = () => void follow(fetchJobs());
    look();
    window.addEventListener("focus", look);
    return () => window.removeEventListener("focus", look);
  }, [follow]);

  // 見直すたびに jobs が新しくなり、次の1回を予約する。つながらない間も続ける
  useEffect(() => {
    if (!jobs.some(isActive)) return;
    const timer = setInterval(() => void follow(fetchJobs()), POLL_MS);
    return () => clearInterval(timer);
  }, [jobs, follow]);

  return {
    jobs,
    error,
    start: (game: string, kind: JobKind) => follow(startJob(game, kind)),
    stop: (game: string) => follow(stopJob(game)),
  };
}
