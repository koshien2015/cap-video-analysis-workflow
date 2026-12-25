import { atBatsHref, capsHref, gameHref, inputHref, registerHref, setupHref } from "../../../useRoute";
import type { Job } from "../../../../../shared/jobs";
import { jobText, useJobs } from "../../../lib/useJobs";
import styles from "./index.module.css";
import { useGameList, type GameRow, type Progress } from "./useGameList";

function Count({ value }: { value: Progress | null }) {
  if (!value) return <>—</>;
  return (
    <span className={value.done ? undefined : styles.rest}>
      {value.text}
      {value.done && <span aria-label="完了"> ✓</span>}
    </span>
  );
}

function Next({ row, job }: { row: GameRow; job: Job | undefined }) {
  if (job) return <a href={job.kind === "caps" ? capsHref(row.id) : setupHref(row.id)}>{jobText(job)}</a>;
  if (row.error) return <span className={styles.error}>読めません: {row.error}</span>;
  return row.nextHref ? <a href={row.nextHref}>{row.next}</a> : <>{row.next}</>;
}

function Row({ row, job }: { row: GameRow; job: Job | undefined }) {
  return (
    <tr>
      <th scope="row">
        {row.opens ? <a href={gameHref(row.id)}>{row.id}</a> : row.id}
        <span className={styles.about}>
          {row.about}{" "}
          {!row.error && (
            <a href={setupHref(row.id)} aria-label={`${row.id} の設定`}>
              設定
            </a>
          )}
        </span>
      </th>
      <td>
        {row.opens ? (
          <a href={inputHref(row.id)} aria-label={`${row.id} の投球の確認と入力 ${row.confirmed?.text}`}>
            <Count value={row.confirmed} />
          </a>
        ) : (
          "—"
        )}
      </td>
      <td>
        <Count value={row.results} />
      </td>
      <td>
        {row.opens ? (
          <a href={atBatsHref(row.id)} aria-label={`${row.id} の打席 ${row.atBats}`}>
            {row.atBats}
          </a>
        ) : (
          "—"
        )}
      </td>
      <td>
        {row.opens ? (
          <a href={capsHref(row.id)} aria-label={`${row.id} のキャップ ${row.caps?.text}`}>
            <Count value={row.caps} />
          </a>
        ) : (
          "—"
        )}
      </td>
      <td className={styles.next}>
        <Next row={row} job={job} />
      </td>
    </tr>
  );
}

export function GameList() {
  const { rows, error, isLoading, reload } = useGameList();
  const { jobs } = useJobs(reload);
  return (
    <div className={styles.page}>
      <div className={styles.head}>
        <h1>試合</h1>
        <a href={registerHref}>＋ 動画を登録</a>
      </div>
      {error && (
        <div role="alert" className={styles.alert}>
          <p>{error}</p>
          <button type="button" onClick={() => void reload()}>
            もう一度読み込む
          </button>
        </div>
      )}
      {isLoading && <p role="status">読み込んでいます…</p>}
      {rows?.length === 0 && <p>試合がまだありません。「動画を登録」から始めてください。</p>}
      {rows && rows.length > 0 && (
        <>
          <div className={styles.scroll}>
            <table>
              <thead>
                <tr>
                  <th scope="col">試合</th>
                  <th scope="col">投球の確認</th>
                  <th scope="col">結果</th>
                  <th scope="col">打席</th>
                  <th scope="col">キャップ</th>
                  <th scope="col">次にすること</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <Row key={row.id} row={row} job={jobs.find((j) => j.game === row.id)} />
                ))}
              </tbody>
            </table>
          </div>
          <p className={styles.note}>
            投球の確認は自動で見つけた区間のうち人が確かめた数、キャップは投球練習を除いた球のうち位置が分かっている数。打席の（仮）は、スコアブックと結び付けていない区切り。
          </p>
        </>
      )}
    </div>
  );
}
