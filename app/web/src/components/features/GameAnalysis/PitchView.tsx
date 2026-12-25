import { useRef } from "react";

import type { Dashboard, Pitch } from "../../../../../shared/analysis";
import { METRIC_UNITS, metricDigits } from "../../../lib/pitches";
import { inputHref } from "../../../useRoute";
import { Film } from "../../ui/Film";
import { Mark } from "../../ui/Mark";
import { PlayerControls } from "../../ui/PlayerControls";
import { PoseStage } from "../../ui/PoseStage";
import ui from "../../ui/ui.module.css";
import { ZoneChart } from "../../ui/ZoneChart";
import zone from "../../ui/ZonePanel.module.css";
import styles from "./index.module.css";
import type { Types } from "./useGameAnalysis";
import { usePitchView } from "./usePitchView";

export function PitchView({ data, pitch, types }: { data: Dashboard; pitch: Pitch; types: Types }) {
  const video = useRef<HTMLVideoElement>(null);
  const view = usePitchView(data, pitch, types, video);
  return (
    <div className={ui.columns}>
      <section className={`${zone.panel} ${ui.sticky}`} aria-label="コースと軌道">
        <div className={styles.top}>
          <div className={styles.kind}>
            <Mark style={view.style} /> {view.style.label}
          </div>
          <dl className={styles.values}>
            {view.headline.map((h) => (
              <div key={h.label}>
                <dt>{h.label}</dt>
                <dd>{h.value}</dd>
              </div>
            ))}
          </dl>
        </div>
        <ZoneChart
          points={view.points}
          zone={pitch.zone}
          curves={view.curves}
          label={`投手側から見た軌道とコース（推定）。${view.course}`}
          hint={view.hint}
        />
      </section>
      <div className={ui.stack}>
        <section className={ui.card}>
          <h2>姿勢</h2>
          {view.skeleton ? (
            <>
              <div className={styles.pair}>
                <PoseStage
                  layers={view.layers}
                  t={view.player.t}
                  cap={view.skeleton.cap}
                  label="投手の骨格とキャップの位置"
                />
                {view.hasVideo && (
                  <div>
                    <Film
                      game={pitch.game}
                      pitch={pitch.id}
                      video={video}
                      preload="auto"
                      onLoadedMetadata={view.player.align}
                      onError={view.dropVideo}
                    />
                  </div>
                )}
              </div>
              <PlayerControls player={view.player} from={view.from} to={view.to} />
              {!view.hasVideo && <p className={ui.sub}>この球の映像はありません。</p>}
            </>
          ) : (
            <p className={ui.sub}>リリースが分からないため、骨格を出せません。</p>
          )}
        </section>
        <section className={ui.card}>
          <h2>
            この球 <a href={inputHref(pitch.game, pitch.id)}>入力を直す</a>
          </h2>
          <dl className={styles.facts}>
            {view.facts.map((f) => (
              <div key={f.label} style={{ display: "contents" }}>
                <dt>{f.label}</dt>
                <dd>{f.value}</dd>
              </div>
            ))}
          </dl>
          <h3>
            フォーム <span className={ui.sub}>推定</span>
          </h3>
          <dl className={styles.facts}>
            {data.metrics.map((m) => {
              const value = pitch.form[m.key] ?? null;
              return (
                <div key={m.key} style={{ display: "contents" }}>
                  <dt title={m.help}>{m.label}</dt>
                  <dd>
                    {value === null
                      ? "測れていない"
                      : `${value.toFixed(metricDigits(m.key))} ${METRIC_UNITS[m.key] ?? ""}`}
                  </dd>
                </div>
              );
            })}
          </dl>
        </section>
      </div>
    </div>
  );
}
