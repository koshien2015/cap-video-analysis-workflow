import type { Job } from "../shared/jobs";
import type { Engine } from "./engine";

const LOG_LINES = 200;

interface Entry {
  job: Job;
  stop: AbortController;
}

/**
 * 解析の順番待ち。GPU とメモリを取り合わないよう、同時に1つだけ動かす。
 * 済んだ区間は作業フォルダに残るので、止めた解析も、もう一度始めれば続きから動く。
 */
export function createJobs(engine: Pick<Engine, "analyze">, reason: (error: unknown) => string) {
  let entries: Entry[] = [];
  const drop = (entry: Entry) => (entries = entries.filter((e) => e !== entry));

  const next = async () => {
    if (entries.some((e) => e.job.state === "running")) return;
    const entry = entries.find((e) => e.job.state === "waiting");
    if (!entry) return;
    const { job, stop } = entry;
    job.state = "running";
    try {
      await engine.analyze(job.game, {
        signal: stop.signal,
        onProgress: (progress) => (job.progress = progress),
        onLog: (line) => (job.log = [...job.log, line].slice(-LOG_LINES)),
      });
      drop(entry);
    } catch (error) {
      if (stop.signal.aborted) drop(entry);
      else Object.assign(job, { state: "failed", error: reason(error) });
    }
    void next();
  };

  const isActive = (game: string) => entries.some((e) => e.job.game === game && e.job.state !== "failed");

  return {
    list: (): Job[] => entries.map((e) => e.job),
    isActive,
    start: (game: string) => {
      if (isActive(game)) return;
      entries = entries.filter((e) => e.job.game !== game);
      entries.push({
        job: { game, state: "waiting", progress: null, error: null, log: [] },
        stop: new AbortController(),
      });
      void next();
    },
    /** 動いているものは、プログラムが本当に終わってから一覧から消える。 */
    stop: (game: string) => {
      const entry = entries.find((e) => e.job.game === game);
      if (!entry) return;
      if (entry.job.state === "running") entry.stop.abort();
      else drop(entry);
    },
  };
}
