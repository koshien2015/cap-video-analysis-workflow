import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import type { ClipModel } from "./useClip";
import type { ScreenModel } from "./useGameScreen";

/** 映像から求めた平均球速。1コマで約3km/h 変わる推定なので、整数にする。 */
export function meanText(kmh: number | null, retiming: boolean, failed: boolean): string {
  if (retiming) return failed ? "計算できていません" : "計算しています…";
  return kmh === null ? "—" : `約${Math.round(kmh)}`;
}

interface Props {
  model: ScreenModel;
  clip: ClipModel;
  /** 自動で求めたコマ */
  auto: number | null;
}

/** 平均球速のもとになる捕球のコマ。自動で決まらない球が多いので、畳まずに出す。 */
export function Catch({ model, clip, auto }: Props) {
  const { input, reaches, catchError } = model;
  const fixed = input.caught !== null;
  const frame = typeof input.caught === "number" ? input.caught : fixed || !reaches ? null : auto;
  const state =
    frame !== null
      ? `${frame} コマ目`
      : input.caught === "none"
        ? "なし"
        : reaches
          ? "自動では決まらなかった"
          : "使わない（捕手まで届かない結果）";
  return (
    <div role="group" aria-label="捕球">
      <div className={styles.tools}>
        <span>
          捕球 {state}
          {(frame !== null || fixed) && <span className={ui.sub}>{fixed ? "（直した）" : "（自動）"}</span>}
        </span>
        <button type="button" disabled={frame === null} onClick={() => frame !== null && clip.show(frame)}>
          捕球のコマを見る
        </button>
        <button
          type="button"
          title="捕手がキャップを捕った最初のコマで押す"
          onClick={() => model.setCaught(clip.now())}
        >
          <kbd>C</kbd> ここで捕球
        </button>
        <button type="button" disabled={input.caught === "none"} onClick={() => model.setCaught("none")}>
          捕球なし
        </button>
        {fixed && (
          <button type="button" onClick={() => model.setCaught(null)}>
            自動の判定に戻す
          </button>
        )}
      </div>
      {catchError && (
        <p role="alert" className={styles.error}>
          {catchError}
        </p>
      )}
    </div>
  );
}
