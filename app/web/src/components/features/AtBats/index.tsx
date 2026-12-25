import { Fragment } from "react";

import type { AtBatRow, AtBatSheet } from "../../../../../shared/at-bats";
import { HALVES } from "../../../lib/pitches";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import { PitchPanel } from "./PitchPanel";
import { Scorebook } from "./Scorebook";
import { CHECK, looseOf, useAtBats, type AtBatsModel } from "./useAtBats";

interface PitchesProps extends Shared {
  pitches: { id: string; count: readonly [number, number] | null }[];
  pinned: boolean;
}

function Pitches({ gameId, sheet, model, pitches, pinned }: PitchesProps) {
  const picked = pitches.find((p) => p.id === model.picked);
  return (
    <>
      <div className={styles.pitches}>
        {pitches.map(({ id, count }, i) => {
          const outcome = sheet.pitches.find((p) => p.id === id)?.outcome || "結果なし";
          const text = count ? count.join("-") : "?";
          const fixed = pinned && i === 0;
          return (
            <button
              key={id}
              type="button"
              aria-pressed={id === model.picked}
              aria-label={`${id} ${outcome} カウント ${text}${fixed ? " 人が決めた始まり" : ""}`}
              onClick={() => model.pick(id)}
            >
              <span className={ui.sub}>
                {fixed && "📌 "}
                {id.replace("pitch-", "")} {text}
              </span>
              {outcome}
            </button>
          );
        })}
      </div>
      {picked && <PitchPanel key={picked.id} gameId={gameId} sheet={sheet} pitch={picked.id} model={model} />}
    </>
  );
}

interface Shared {
  gameId: string;
  sheet: AtBatSheet;
  model: AtBatsModel;
}

function Loose({ ids, ...rest }: Shared & { ids: string[] }) {
  if (!ids.length) return null;
  return (
    <li className={`${ui.card} ${ui.alert}`}>
      <h3 className={styles.name}>どの打席か決まらない球</h3>
      <p className={styles.note}>この中か、前後の打席から、次の打席の最初の球を押してください。</p>
      <Pitches {...rest} pitches={ids.map((id) => ({ id, count: null }))} pinned={false} />
    </li>
  );
}

/** settled は、次の打席までに決まらない球が残っていないか */
function Row({ row, settled, ...rest }: Shared & { row: AtBatRow; settled: boolean }) {
  const check = row.status === CHECK;
  return (
    <li className={`${ui.card} ${check ? ui.alert : ""}`}>
      <div className={ui.row}>
        <h3 className={styles.name}>
          {row.seq}. {row.inning !== null && `${row.inning}回${row.half ? HALVES[row.half] : ""} `}
          {row.batter ?? `${row.seq}人目`} <span className={ui.sub}>{row.side ?? "左右不明"}</span>
        </h3>
        <span>{row.result || "結果なし"}</span>
        <span className={check ? styles.check : ui.sub}>{row.status}</span>
        {check && settled && row.pitches.length > 0 && (
          <button type="button" disabled={rest.model.busy} onClick={() => rest.model.agree(row)}>
            この区切りで合っている
          </button>
        )}
      </div>
      {row.note && check && <p className={styles.note}>{row.note}</p>}
      {row.pitches.length ? (
        <Pitches {...rest} pitches={row.pitches} pinned={row.pinned} />
      ) : (
        <p className={ui.sub}>この打席の球は、映像にありません。</p>
      )}
    </li>
  );
}

export function AtBats({ gameId, pitchId }: { gameId: string; pitchId: string | null }) {
  const model = useAtBats(gameId, pitchId);
  const { sheet } = model;
  const shared = sheet && { gameId, sheet, model };
  const loose = sheet && looseOf(sheet);
  return (
    <div className={ui.page}>
      <h1 className={styles.title}>{gameId} の打席</h1>
      {model.error && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>{model.error}</p>
          <button type="button" onClick={model.reload}>
            もう一度読み込む
          </button>
        </div>
      )}
      {!sheet && !model.error && <p role="status">読み込んでいます…</p>}
      {sheet && shared && loose && (
        <>
          <Scorebook sheet={sheet} model={model} />
          {model.failure && (
            <div role="alert" className={`${ui.card} ${ui.alert}`}>
              <p>
                <strong>変えられませんでした。</strong> {model.failure}
              </p>
              <button type="button" onClick={model.reload}>
                読み直す
              </button>
            </div>
          )}
          {sheet.rows.length === 0 ? (
            <p>まだ打席に分けられません。投球の結果を入力するか、スコアブックと結び付けてください。</p>
          ) : (
            <>
              <div className={`${ui.row} ${styles.bar}`}>
                <strong>
                  {sheet.rows.length}打席{model.toCheck > 0 && `、要確認 ${model.toCheck}`}
                </strong>
                <button type="button" disabled={!model.canUndo || model.busy} onClick={() => void model.undo()}>
                  元に戻す
                </button>
                <button type="button" disabled={!sheet.fixes.length || model.busy} onClick={model.clear}>
                  全部を自動に戻す
                </button>
                <span role="status" className={ui.sub}>
                  {model.busy ? "割り当て直しています…" : model.saved && "保存しました"}
                </span>
              </div>
              <p className={ui.sub}>
                区切りが違うときは、次の打席の最初の球を押す。決めた所（📌）は固定し、残りを自動で割り当て直す。
              </p>
              <ol className={styles.rows}>
                <Loose {...shared} ids={loose.before} />
                {sheet.rows.map((row) => {
                  const ids = loose.after.get(row.seq) ?? [];
                  return (
                    <Fragment key={row.seq}>
                      <Row row={row} settled={ids.length === 0} {...shared} />
                      <Loose {...shared} ids={ids} />
                    </Fragment>
                  );
                })}
              </ol>
            </>
          )}
        </>
      )}
    </div>
  );
}
