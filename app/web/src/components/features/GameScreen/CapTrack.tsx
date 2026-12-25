import type { CapSheet } from "../../../../../shared/caps";
import { jobText } from "../../../lib/useJobs";
import { setupHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import styles from "./caps.module.css";
import type { CapsModel } from "./useCaps";

/** 軌道を求める仕事の、始め方と進み具合。 */
export function CapTrack({ gameId, sheet, model }: { gameId: string; sheet: CapSheet; model: CapsModel }) {
  const { job, active } = model;
  const setup = <a href={setupHref(gameId)}>撮影範囲の画面へ</a>;
  return (
    <section className={styles.track} aria-label="軌道を求める">
      {model.jobError && <p role="alert">{model.jobError}</p>}
      {job && active && (
        <>
          <p role="status">{jobText(job)}</p>
          <progress
            className={styles.progress}
            aria-label="進み具合"
            max={job.progress?.total || 1}
            value={job.progress?.done ?? 0}
          />
          {job.kind === "caps" && (
            <div className={ui.row}>
              <button type="button" onClick={model.stop}>
                止める
              </button>
              <span className={ui.sub}>動画を最初から1回読む。止めると、次は最初からやり直す。</span>
            </div>
          )}
        </>
      )}
      {job?.state === "failed" && (
        <div role="alert">
          <p>
            <strong>軌道を求められませんでした。</strong> {job.error}
          </p>
          <details>
            <summary>記録</summary>
            <pre className={styles.log}>{job.log.join("\n")}</pre>
          </details>
        </div>
      )}
      {!active && !sheet.placed && <p>先に、投手板とベースの位置を決めてください。{setup}</p>}
      {!active && sheet.placed && !sheet.video && <p>動画が前の場所にありません。選び直してください。{setup}</p>}
      {!active && sheet.placed && sheet.video && (
        <div className={ui.row}>
          <button type="button" className={sheet.tracked ? undefined : ui.primary} onClick={model.track}>
            {sheet.tracked ? "軌道をもう一度求める" : "軌道を求める"}
          </button>
          <span className={ui.sub}>
            {sheet.model
              ? "モデルで位置を求め、読み取り用の画像を切り出す。人が読んだ位置は変わらない。"
              : "モデル（models/cap.onnx）が無いので、読み取り用の画像だけを切り出す。"}
          </span>
        </div>
      )}
    </section>
  );
}
