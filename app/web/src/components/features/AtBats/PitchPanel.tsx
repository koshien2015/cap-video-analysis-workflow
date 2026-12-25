import { useState } from "react";

import type { AtBatSheet } from "../../../../../shared/at-bats";
import { videoSrc } from "../../../lib/api";
import { inputHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import { guess, linkOf, type AtBatsModel } from "./useAtBats";

interface Props {
  gameId: string;
  sheet: AtBatSheet;
  pitch: string;
  model: AtBatsModel;
}

/** 選んだ球の映像と、「ここから次の打席」の決め方。 */
export function PitchPanel({ gameId, sheet, pitch, model }: Props) {
  const link = linkOf(sheet, pitch);
  const fixed = sheet.fixes.find((f) => f.pitch === pitch);
  const [order, setOrder] = useState(() => fixed?.order ?? guess(sheet, pitch));
  return (
    <section className={styles.panel} aria-label={`${pitch} の直し`}>
      <video
        src={videoSrc(gameId, pitch)}
        controls
        muted
        playsInline
        preload="metadata"
        aria-label={`${pitch} の映像`}
      />
      <div className={ui.stack}>
        <strong>{pitch}</strong>
        {link && (
          <label className={ui.field}>
            打者
            <select value={order ?? ""} onChange={(e) => setOrder(Number(e.target.value))}>
              {link.atBats.map((a) => (
                <option key={a.order} value={a.order}>
                  {a.inning}回 {a.batter} {a.result}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className={ui.row}>
          <button
            type="button"
            className={ui.primary}
            disabled={model.busy}
            onClick={() => model.begin(pitch, link ? order : null)}
          >
            この球から打席を始める
          </button>
          {fixed && (
            <button type="button" disabled={model.busy} onClick={() => model.release(pitch)}>
              自動に戻す
            </button>
          )}
        </div>
        <a href={inputHref(gameId, pitch)}>この球の結果を直す</a>
      </div>
    </section>
  );
}
