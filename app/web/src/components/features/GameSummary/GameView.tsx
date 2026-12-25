import { gameHref } from "../../../useRoute";
import { groupByType, styleOf } from "../../../lib/pitches";
import { Stats } from "../../../lib/stats";
import { Mark } from "../../ui/Mark";
import { PlayerControls } from "../../ui/PlayerControls";
import { PoseStage } from "../../ui/PoseStage";
import { TypeRates } from "../../ui/Rates";
import { Select } from "../../ui/Select";
import ui from "../../ui/ui.module.css";
import { usePlayer } from "../../ui/usePlayer";
import { ZoneOverview } from "../../ui/ZoneOverview";
import styles from "./index.module.css";
import type { GameModel } from "./useGameSummary";

const FROM = -1;
const TO = 0.6;

function Poses({ model }: { model: GameModel }) {
  const player = usePlayer({ from: FROM, to: TO });
  return (
    <section className={ui.card}>
      <h2>
        球種ごとの姿勢 <span className={ui.sub}>{model.posed && `${model.posed}を`}リリースでそろえた中央値</span>
      </h2>
      {model.poses.length > 0 ? (
        <>
          <ul className={styles.legend}>
            {model.poses.map((p) => (
              <li key={p.style.label}>
                <Mark style={p.style} /> {p.style.label} {p.count}球
              </li>
            ))}
          </ul>
          <PoseStage layers={model.layers} t={player.t} label="球種ごとの骨格の重ね合わせ" />
          <PlayerControls player={player} from={FROM} to={TO} />
          {model.filter.side && <p className={ui.sub}>打者の左右の絞り込みは、姿勢には効かない。</p>}
        </>
      ) : (
        <p className={ui.sub}>{model.filter.pitcher ? "骨格がある球がありません。" : "投手を1人選ぶと出ます。"}</p>
      )}
    </section>
  );
}

function AtBats({ model }: { model: GameModel }) {
  if (!model.atBats.length) return null;
  return (
    <section className={ui.card}>
      <h2>
        打席 <span className={ui.sub}>押すと、その球の映像と姿勢を見る</span>
      </h2>
      <div className={ui.scroll}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th scope="col">打者</th>
              <th scope="col">結果</th>
              <th scope="col">配球</th>
            </tr>
          </thead>
          <tbody>
            {model.atBats.map((a) => (
              <tr key={a.key}>
                <td>
                  <a href={gameHref(a.pitches[0]?.game ?? "", a.pitches[0]?.id)}>{a.title}</a>
                  <br />
                  <span className={ui.sub}>{a.about}</span>
                </td>
                <td>
                  {a.result}
                  {a.warning && <div className={styles.warning}>{a.warning}</div>}
                </td>
                <td className={ui.wrap}>
                  <span className={styles.chips}>
                    {a.pitches.map((p) => (
                      <a
                        key={p.key}
                        href={gameHref(p.game, p.id)}
                        title={`${Stats.typeOf(p)}｜${p.outcome || "結果未入力"}`}
                        aria-label={`${p.count ? `${p.count[0]}-${p.count[1]} から` : "カウント不明"} ${Stats.typeOf(p)} ${p.outcome || "結果未入力"}`}
                      >
                        <Mark style={styleOf(model.types, p.type)} />
                        {p.count ? p.count.join("-") : "?"}
                      </a>
                    ))}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={ui.sub}>数字は、投げる前のボールとストライク。? は決められないカウント。</p>
    </section>
  );
}

function Counts({ model }: { model: GameModel }) {
  const groups = groupByType(model.pitches, model.types);
  if (!model.pitches.some((p) => p.count)) return null;
  return (
    <section className={ui.card}>
      <h2>カウント別の球種</h2>
      <div className={ui.scroll}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th scope="col">投げる前のカウント</th>
              {groups.map((g) => (
                <th key={g.style.label} scope="col">
                  <Mark style={g.style} /> {g.style.label}
                </th>
              ))}
              <th scope="col">合計</th>
            </tr>
          </thead>
          <tbody>
            {model.counts.map((row) => (
              <tr key={row.label}>
                <td>{row.label}</td>
                {groups.map((g) => (
                  <td key={g.style.label}>{row.pitches.filter((p) => Stats.typeOf(p) === g.style.label).length}球</td>
                ))}
                <td>{row.pitches.length}球</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function GameView({ model }: { model: GameModel }) {
  const { filter, setFilter } = model;
  return (
    <>
      <form className={ui.filters} aria-label="絞り込み" onSubmit={(e) => e.preventDefault()}>
        {model.videoOptions.length > 0 && (
          <Select
            label="映像"
            value={filter.video}
            options={model.videoOptions}
            all="全部"
            onChange={(video) => setFilter({ video })}
          />
        )}
        <Select
          label="投手"
          value={filter.pitcher}
          options={model.pitchers}
          all="全員"
          onChange={(pitcher) => setFilter({ pitcher })}
        />
        <Select
          label="球種"
          value={filter.type}
          options={model.typeOptions}
          all="すべて"
          onChange={(type) => setFilter({ type })}
        />
        <Select
          label="打者"
          value={filter.side}
          options={model.sideOptions}
          all="左右とも"
          onChange={(side) => setFilter({ side })}
        />
      </form>
      {model.pitches.length === 0 && <p>条件に合う球がありません。</p>}
      {model.pitches.length > 0 && (
        <div className={ui.columns}>
          <div className={ui.sticky}>
            <ZoneOverview
              pitches={model.pitches}
              types={model.types}
              onPick={(p) => {
                window.location.hash = gameHref(p.game, p.id);
              }}
            />
          </div>
          <div className={ui.stack}>
            <Poses model={model} />
            <TypeRates pitches={model.pitches} types={model.types} />
            <AtBats model={model} />
            <Counts model={model} />
          </div>
        </div>
      )}
    </>
  );
}
