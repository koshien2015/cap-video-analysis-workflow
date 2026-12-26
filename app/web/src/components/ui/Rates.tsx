import { groupByType, type MarkStyle } from "../../lib/pitches";
import type { Pitch } from "../../../../shared/analysis";
import { Stats, type Ratio, type Summary } from "../../lib/stats";
import { Mark } from "./Mark";
import ui from "./ui.module.css";

/** これより少ない分母の割合は、出しても判断に使えない */
const MIN = 10;
const RATES: { key: Exclude<keyof Summary, "count">; label: string; help: string }[] = [
  { key: "zone", label: "ゾーン率", help: "ゾーンの目安に入った球 / コースとゾーンが分かる球" },
  { key: "whiff", label: "空振り率", help: "空振り / 振った球" },
  { key: "ball", label: "ボール率", help: "ボールと死球 / 結果が分かる球" },
  { key: "hit", label: "被安打率", help: "打球（安打） / 打球" },
];
const percent = (v: number) => Math.round(v * 100);

function Share({ ratio: [a, n] }: { ratio: Ratio }) {
  const range = n >= MIN ? Stats.wilson(a, n) : null;
  if (!range) {
    return (
      <span className={ui.sub}>
        まだ判断できない
        <br />
        {n ? `${a}/${n}球` : "0球"}
      </span>
    );
  }
  const x = (v: number) => v * 90 + 3;
  return (
    <>
      <b>{percent(a / n)}%</b>{" "}
      <span className={ui.sub}>
        {a}/{n}球
      </span>
      <svg
        viewBox="0 0 96 10"
        width="96"
        style={{ display: "block" }}
        role="img"
        aria-label={`95%の範囲 ${percent(range[0])}〜${percent(range[1])}%`}
      >
        <line x1="3" x2="93" y1="5" y2="5" stroke="var(--line)" />
        <line x1={x(range[0])} x2={x(range[1])} y1="5" y2="5" stroke="var(--ink)" strokeWidth="2" />
        <circle cx={x(a / n)} cy="5" r="4" fill="var(--ink)" />
      </svg>
    </>
  );
}

/** 1コマで約3km/h 変わる推定なので、最高は出さず、整数にする。 */
function MeanSpeed({ pitches }: { pitches: Pitch[] }) {
  const { of, mean } = Stats.speeds(pitches, "meanSpeed");
  if (mean === null) return <span className={ui.sub}>なし</span>;
  return (
    <>
      <b>約{Math.round(mean)}</b>
      <br />
      <span className={ui.sub}>{of.join("/")}球で推定</span>
    </>
  );
}

function Speed({ pitches }: { pitches: Pitch[] }) {
  const { of, mean, max } = Stats.speeds(pitches);
  if (mean === null || max === null) return <span className={ui.sub}>未入力</span>;
  return (
    <>
      <b>平均 {mean.toFixed(1)}</b> 最高 {max}
      <br />
      <span className={ui.sub}>{of.join("/")}球で測定</span>
    </>
  );
}

export const RateHeads = () =>
  RATES.map((r) => (
    <th key={r.key} scope="col" title={r.help}>
      {r.label}
    </th>
  ));

export function RateCells({ pitches }: { pitches: Pitch[] }) {
  const summary = Stats.summarize(pitches);
  return RATES.map((r) => (
    <td key={r.key}>
      <Share ratio={summary[r.key]} />
    </td>
  ));
}

export function TypeRates({ pitches, types }: { pitches: Pitch[]; types: Map<string, MarkStyle> }) {
  const typed = pitches.filter((p) => p.type).length;
  const hasSpeed = pitches.some((p) => p.speed !== null);
  const hasMean = pitches.some((p) => p.meanSpeed !== null);
  return (
    <section className={ui.card}>
      <h2>球種ごとの結果</h2>
      <div className={ui.scroll}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th scope="col">球種</th>
              <th scope="col">投げた割合</th>
              <RateHeads />
              {hasSpeed && <th scope="col">初速（ガン、km/h）</th>}
              {hasMean && <th scope="col">平均球速（映像、km/h）</th>}
            </tr>
          </thead>
          <tbody>
            {groupByType(pitches, types).map(({ style, pitches: own }) => (
              <tr key={style.label}>
                <td>
                  <Mark style={style} /> {style.label}
                </td>
                <td>
                  {style.label === Stats.UNTYPED ? (
                    `${own.length}球`
                  ) : (
                    <>
                      <b>{percent(own.length / typed)}%</b>{" "}
                      <span className={ui.sub}>
                        {own.length}/{typed}球
                      </span>
                    </>
                  )}
                </td>
                <RateCells pitches={own} />
                {hasSpeed && (
                  <td>
                    <Speed pitches={own} />
                  </td>
                )}
                {hasMean && (
                  <td>
                    <MeanSpeed pitches={own} />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={ui.sub}>横線は95%の範囲で、短いほど確か。分母が10球未満のものは判断できない。ゾーン率は推定。</p>
      {hasMean && (
        <p className={ui.sub}>
          平均球速はリリースから捕球までの推定で、ファウルや打球は除く。スピードガンの初速とは別の数値なので、比べない。
        </p>
      )}
    </section>
  );
}
