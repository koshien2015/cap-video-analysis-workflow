import { jobText } from "../../../lib/useJobs";
import { gameHref, inputHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import type { AnalysisModel } from "./useAnalysis";
import type { SetupModel } from "./useGameSetup";

interface Props {
  gameId: string;
  model: SetupModel;
  analysis: AnalysisModel;
}

export function Analysis({ gameId, model, analysis }: Props) {
  const { job, active, remaining, error } = analysis;
  const analyzed = model.settings?.analyzed ?? false;
  return (
    <section className={ui.card} aria-label="解析">
      <h2>解析</h2>
      {error && <p role="alert">{error}</p>}
      {job && active && (
        <>
          <p role="status">{jobText(job)}</p>
          <progress
            className={styles.progress}
            aria-label="解析の進み具合"
            max={job.progress?.total || 1}
            value={job.progress?.done ?? 0}
          />
          <div className={ui.row}>
            <button type="button" onClick={() => void analysis.stop()}>
              {job.kind === "caps" ? "止める" : "解析を止める"}
            </button>
            <span className={ui.sub}>
              この画面は閉じても構いません。アプリを終わると解析も止まりますが、次に続きから動かせます。
            </span>
          </div>
        </>
      )}
      {job?.state === "failed" && (
        <div role="alert" className={ui.alert} style={{ padding: 12 }}>
          <p>
            <strong>解析に失敗しました。</strong> {job.error}
          </p>
          <details>
            <summary>記録</summary>
            <pre className={styles.log}>{job.log.join("\n")}</pre>
          </details>
        </div>
      )}
      {!active && analyzed && (
        <p>
          解析は済んでいます。<a href={inputHref(gameId)}>投球の確認と入力</a>、<a href={gameHref(gameId)}>分析</a>
        </p>
      )}
      {!active && !job && remaining.length > 0 && (
        <p className={ui.sub}>
          {analyzed ? "今の設定ではまだ行っていない工程: " : "これから行う工程: "}
          {remaining.join("、")}
        </p>
      )}
    </section>
  );
}
