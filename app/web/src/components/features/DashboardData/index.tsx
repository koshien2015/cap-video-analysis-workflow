import type { ReactNode } from "react";

import type { Dashboard } from "../../../../../shared/analysis";
import styles from "./index.module.css";
import { useDashboardData } from "./useDashboardData";

/** 分析のデータを読み、中の画面へ渡す。古い結果を見せている間は、そう分かるようにする。 */
export function DashboardData({ children }: { children: (data: Dashboard) => ReactNode }) {
  const { phase, error, data, retry } = useDashboardData();
  return (
    <>
      {phase === "checking" && !data && (
        <p role="status" className={styles.bar}>
          読み込んでいます…
        </p>
      )}
      {phase === "building" && (
        <p role="status" className={styles.bar}>
          {data ? "入力が変わったので作り直しています。下は前の結果です（古い）。" : "分析の結果を作っています。"}
        </p>
      )}
      {phase === "failed" && (
        <div role="alert" className={`${styles.bar} ${styles.alert}`}>
          <p>
            {data ? "最新にできませんでした。下は前の結果です（古い）。" : "分析の結果を出せませんでした。"}
            {"\n"}
            {error}
          </p>
          <button type="button" onClick={retry}>
            もう一度試す
          </button>
        </div>
      )}
      {phase === "ready" && !data && <p className={styles.bar}>試合がまだありません。</p>}
      {data && children(data)}
    </>
  );
}
