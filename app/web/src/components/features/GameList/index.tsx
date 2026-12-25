import { atBatsHref, capsHref, gameHref, registerHref, setupHref } from "../../../useRoute";
import type { Job } from "../../../../../shared/jobs";
import { jobText, useJobs } from "../../../lib/useJobs";
import styles from "./index.module.css";
import { MatchForm } from "./MatchForm";
import { useGameList, type GameRow, type MatchRow, type Progress } from "./useGameList";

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

const COLUMNS = 6;

function MatchHead({ match, onEdit }: { match: MatchRow; onEdit: () => void }) {
  return (
    <>
      <span className={styles.tools}>
        <a href={registerHref(match.name)} aria-label={`${match.name} に映像を足す`}>
          ＋ 映像を足す
        </a>
        <button type="button" onClick={onEdit} aria-label={`${match.name} を直す`}>
          試合を直す
        </button>
      </span>
      <a className={styles.name} href={gameHref(match.videos[0] ?? "")}>
        {match.name}
      </a>
      <span className={styles.about}>{match.about || "日付と会場は未入力"}</span>
    </>
  );
}

function Row({ row, number, job }: { row: GameRow; number: number; job: Job | undefined }) {
  return (
    <tr>
      <th scope="row">
        映像{number} {row.opens ? <a href={gameHref(row.id)}>{row.id}</a> : row.id}
        <span className={styles.about}>
          {!row.error && (
            <a href={setupHref(row.id)} aria-label={`${row.id} の設定`}>
              設定
            </a>
          )}
        </span>
      </th>
      <td>
        {row.opens ? (
          <a href={gameHref(row.id)} aria-label={`${row.id} の投球の確認と入力 ${row.confirmed?.text}`}>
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
  const { matches, known, error, isLoading, reload, editing, edit, saved } = useGameList();
  const { jobs } = useJobs(reload);
  return (
    <div className={styles.page}>
      <div className={styles.head}>
        <h1>試合</h1>
        <a href={registerHref()}>＋ 動画を登録</a>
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
      {matches?.length === 0 && <p>試合がまだありません。「動画を登録」から始めてください。</p>}
      {matches && matches.length > 0 && (
        <>
          <div className={styles.scroll}>
            <table>
              <thead>
                <tr>
                  <th scope="col">試合と映像</th>
                  <th scope="col">投球の確認</th>
                  <th scope="col">結果</th>
                  <th scope="col">打席</th>
                  <th scope="col">キャップ</th>
                  <th scope="col">次にすること</th>
                </tr>
              </thead>
              {matches.map((match) => (
                <tbody key={match.videos[0]}>
                  <tr>
                    <th scope="rowgroup" colSpan={COLUMNS} className={styles.match}>
                      {editing !== null && editing === match.videos[0] ? (
                        <MatchForm
                          match={known.find((m) => m.videos[0] === editing) ?? match}
                          matches={known}
                          onSaved={saved}
                          onCancel={() => edit(null)}
                        />
                      ) : (
                        <MatchHead match={match} onEdit={() => edit(match.videos[0] ?? null)} />
                      )}
                    </th>
                  </tr>
                  {match.rows.map((row, i) => (
                    <Row key={row.id} row={row} number={i + 1} job={jobs.find((j) => j.game === row.id)} />
                  ))}
                </tbody>
              ))}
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
