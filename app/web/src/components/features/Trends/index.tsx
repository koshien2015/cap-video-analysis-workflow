import type { Dashboard } from "../../../../../shared/analysis";
import { gameHref } from "../../../useRoute";
import { RateCells, RateHeads, TypeRates } from "../../ui/Rates";
import { Select } from "../../ui/Select";
import ui from "../../ui/ui.module.css";
import { ZoneOverview } from "../../ui/ZoneOverview";
import styles from "./index.module.css";
import { useTrends, type TrendsModel } from "./useTrends";

const THIRDS = ["小さい", "中くらい", "大きい"];

function Compare({ model }: { model: TrendsModel }) {
  return (
    <section className={ui.card}>
      <h2>
        投手くらべ <span className={ui.sub}>名前を押すと、その投手を見る</span>
      </h2>
      <div className={ui.scroll}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th scope="col">投手</th>
              <th scope="col">チーム</th>
              <th scope="col">球数</th>
              <RateHeads />
            </tr>
          </thead>
          <tbody>
            {model.compare.map((row) => (
              <tr key={row.id} className={row.id === model.filter.pitcher ? ui.on : undefined}>
                <td>
                  <button type="button" className={styles.link} onClick={() => model.choosePitcher(row.id)}>
                    {row.name}
                  </button>
                </td>
                <td>{row.team}</td>
                <td>{row.pitches.length}</td>
                <RateCells pitches={row.pitches} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Relations({ model }: { model: TrendsModel }) {
  return (
    <section className={ui.card}>
      <h2>
        フォームとボールの関係 <span className={ui.sub}>推定</span>
      </h2>
      <p className={ui.sub}>
        {model.name}
        の全試合で計算する（上の絞り込みは投手だけが効く）。同じ試合・同じ球種の中で、数値の小さい順に3つに分けてボールの割合を比べた。関係があっても、原因とは限らない。
        {model.untyped > 0 && ` 球種未入力の${model.untyped}球は、球種の違いが混ざっている。`}
      </p>
      <div className={ui.scroll}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th scope="col">数値</th>
              <th scope="col">判定</th>
              <th scope="col">ボールの割合</th>
              <th scope="col">相関</th>
              <th scope="col">試合ごとの相関</th>
            </tr>
          </thead>
          <tbody>
            {model.relations.map((r) => (
              <tr key={r.key}>
                <td className={ui.wrap}>
                  <b>{r.label}</b>
                  <br />
                  <span className={ui.sub}>{r.help}</span>
                </td>
                <td>
                  {r.verdict}
                  <br />
                  <span className={ui.sub}>{r.base}</span>
                </td>
                <td>
                  {r.thirds.map(([a, n], i) => (
                    <div key={THIRDS[i]} className={styles.bar}>
                      <span>{THIRDS[i]}</span>
                      <span className={styles.track}>
                        <span style={{ width: `${n ? (a / n) * 100 : 0}%` }} />
                      </span>
                      <span>{n ? `${Math.round((a / n) * 100)}% ${a}/${n}` : "0球"}</span>
                    </div>
                  ))}
                </td>
                <td>
                  {r.r}
                  <br />
                  <span className={ui.sub}>{r.chance}</span>
                </td>
                <td>
                  {r.games.map((g) => (
                    <div key={g}>{g}</div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>
        安定度 <span className={ui.sub}>球種ごとのばらつき。小さいほど、同じ形で投げている</span>
      </h3>
      {model.steadiness.length ? (
        <div className={ui.scroll}>
          <table className={ui.table}>
            <thead>
              <tr>
                <th scope="col">球種</th>
                {model.steadyHeads.map((h) => (
                  <th key={h.key} scope="col" title={h.help}>
                    {h.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {model.steadiness.map((s) => (
                <tr key={s.label}>
                  <td>{s.label}</td>
                  {s.values.map((v, i) => (
                    <td key={model.steadyHeads[i]?.key}>{v}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className={ui.sub}>結果が分かる球が5球以上ある球種がありません。</p>
      )}
    </section>
  );
}

export function Trends({ data }: { data: Dashboard }) {
  const model = useTrends(data);
  const { filter, setFilter } = model;
  return (
    <div className={ui.page}>
      <h1 className={styles.title}>全試合の傾向</h1>
      <form className={ui.filters} aria-label="絞り込み" onSubmit={(e) => e.preventDefault()}>
        <Select label="投手" value={filter.pitcher} options={model.pitcherOptions} onChange={model.choosePitcher} />
        <Select
          label="試合"
          value={filter.game}
          options={model.gameOptions}
          all="すべて"
          onChange={(game) => setFilter({ game })}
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
      <div className={ui.columns}>
        {model.pitches.length > 0 ? (
          <ZoneOverview
            pitches={model.pitches}
            types={model.types}
            onPick={(p) => {
              window.location.hash = gameHref(p.game, p.id);
            }}
          />
        ) : (
          <p>条件に合う球がありません。</p>
        )}
        <div className={ui.stack}>
          <Compare model={model} />
          <TypeRates pitches={model.pitches} types={model.types} />
        </div>
      </div>
      <Relations model={model} />
    </div>
  );
}
