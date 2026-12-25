import styles from "./index.module.css";
import { useAnalysis } from "./useAnalysis";

export function Analysis() {
  const { phase, error, page, src, retry } = useAnalysis();
  return (
    <div className={styles.page}>
      {phase === "checking" && !src && (
        <p role="status" className={styles.bar}>
          確かめています…
        </p>
      )}
      {phase === "building" && (
        <p role="status" className={styles.bar}>
          {src ? "入力が変わったので作り直しています。下は前の結果です（古い）。" : "分析画面を作っています。"}
        </p>
      )}
      {phase === "failed" && (
        <div role="alert" className={`${styles.bar} ${styles.alert}`}>
          <p>
            {src ? "最新にできませんでした。下は前の結果です（古い）。" : "分析画面を作れませんでした。"}
            {"\n"}
            {error}
          </p>
          <button type="button" onClick={retry}>
            もう一度試す
          </button>
        </div>
      )}
      {phase === "ready" && !src && <p className={styles.bar}>試合がまだありません。</p>}
      {src && <iframe key={page} className={styles.frame} src={src} title="全試合の分析" allow="fullscreen" />}
    </div>
  );
}
