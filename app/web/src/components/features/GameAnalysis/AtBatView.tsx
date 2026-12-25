import type { Dashboard } from "../../../../../shared/analysis";
import { gameHref } from "../../../useRoute";
import { Mark } from "../../ui/Mark";
import { PlayerControls } from "../../ui/PlayerControls";
import { PoseStage } from "../../ui/PoseStage";
import ui from "../../ui/ui.module.css";
import { usePlayer } from "../../ui/usePlayer";
import { ZoneChart } from "../../ui/ZoneChart";
import zone from "../../ui/ZonePanel.module.css";
import styles from "./index.module.css";
import { useAtBatView } from "./useAtBatView";
import type { AtBatRow, Types } from "./useGameAnalysis";

const FROM = -1;
const TO = 0.6;

export function AtBatView({ data, atBat, types }: { data: Dashboard; atBat: AtBatRow; types: Types }) {
  const view = useAtBatView(data, atBat, types);
  const player = usePlayer({ from: FROM, to: TO });
  return (
    <div className={ui.columns}>
      <section className={`${zone.panel} ${ui.sticky}`} aria-label="配球">
        <div className={zone.head}>
          <div className={styles.top}>
            <div className={styles.kind}>{atBat.result}</div>
            <p className={zone.note}>{view.about}</p>
          </div>
          <div className={zone.switch} role="group" aria-label="図に出すもの">
            <button type="button" aria-pressed={!view.trails} onClick={() => view.setTrails(false)}>
              順番
            </button>
            <button type="button" aria-pressed={view.trails} onClick={() => view.setTrails(true)}>
              全球の軌道
            </button>
          </div>
        </div>
        <ZoneChart
          points={view.points}
          zone={view.zone}
          curves={view.curves}
          links={view.links}
          selected={view.selected}
          label="投手側から見た配球（推定）"
          hint="番号は投げた順。押した球の軌道と姿勢が濃くなる"
          onPick={view.select}
        />
        <p className={zone.note}>{view.note}</p>
      </section>
      <div className={ui.stack}>
        {atBat.warning && (
          <p role="note" className={`${ui.card} ${styles.warning}`}>
            {atBat.warning}
          </p>
        )}
        <section className={ui.card}>
          <h2>配球</h2>
          <div className={ui.scroll}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th scope="col">順番</th>
                  <th scope="col">カウント</th>
                  <th scope="col">球種</th>
                  <th scope="col">結果</th>
                  {view.hasSpeed && <th scope="col">球速</th>}
                  <th scope="col">コース</th>
                  <th scope="col">
                    <span className={ui.hidden}>詳しく</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {view.rows.map((row) => (
                  <tr key={row.key} className={row.key === view.selected ? ui.on : undefined}>
                    <td>
                      <button
                        type="button"
                        aria-pressed={row.key === view.selected}
                        onClick={() => view.select(row.key)}
                      >
                        {row.number}球目
                      </button>
                    </td>
                    <td>{row.count}</td>
                    <td>
                      <Mark style={row.style} /> {row.style.label}
                    </td>
                    <td>{row.outcome}</td>
                    {view.hasSpeed && <td>{row.speed}</td>}
                    <td className={ui.wrap}>{row.course}</td>
                    <td>
                      <a href={gameHref(row.game, row.id)} aria-label={`${row.number}球目を詳しく見る`}>
                        詳しく
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className={ui.sub}>カウントは、投げる前のボールとストライク。</p>
        </section>
        <section className={ui.card}>
          <h2>
            姿勢 <span className={ui.sub}>リリースでそろえ、選んだ球を濃くする</span>
          </h2>
          <PoseStage layers={view.layers} t={player.t} label="打席の全球の骨格の重ね合わせ" />
          <PlayerControls player={player} from={FROM} to={TO} />
          {!view.hasPose && <p className={ui.sub}>選んだ球はリリースが分からないため、骨格がありません。</p>}
        </section>
      </div>
    </div>
  );
}
