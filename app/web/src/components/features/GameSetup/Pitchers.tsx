import type { PitcherRow } from "../../../../../shared/setup";
import { inputHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import type { SetupModel } from "./useGameSetup";

const TEAMS: { value: PitcherRow["team"]; label: string }[] = [
  { value: "", label: "決めない" },
  { value: "own", label: "自チーム" },
  { value: "opponent", label: "相手" },
];

export function Pitchers({ gameId, model }: { gameId: string; model: SetupModel }) {
  const { settings, draft } = model;
  if (!settings || !draft) return null;
  return (
    <section className={ui.card}>
      <h2>投手</h2>
      {!settings.analyzed && <p>解析が終わると、どの球から誰が投げたかを決められます。後からで構いません。</p>}
      {settings.analyzed && (
        <>
          <p className={ui.sub}>
            投手が替わるたびに1行足す。球は<a href={inputHref(gameId)}>投球の確認</a>で確かめられる。
          </p>
          {draft.pitchers.map((row, i) => (
            <div key={i} className={styles.pitcher} role="group" aria-label={`投手 ${i + 1}`}>
              <label className={ui.field}>
                名前
                <input
                  value={row.name}
                  maxLength={100}
                  onChange={(e) => model.changePitcher(i, { name: e.target.value })}
                />
              </label>
              <label className={ui.field}>
                この球から
                <select value={row.fromPitch} onChange={(e) => model.changePitcher(i, { fromPitch: e.target.value })}>
                  {!settings.pitches.includes(row.fromPitch) && <option>{row.fromPitch}</option>}
                  {settings.pitches.map((id) => (
                    <option key={id}>{id}</option>
                  ))}
                </select>
              </label>
              <label className={ui.field}>
                チーム
                <select
                  value={row.team}
                  onChange={(e) =>
                    model.changePitcher(i, { team: TEAMS.find((t) => t.value === e.target.value)?.value ?? "" })
                  }
                >
                  {TEAMS.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className={ui.field}>
                試合をまたぐ目印
                <input
                  value={row.person}
                  maxLength={100}
                  list="people"
                  onChange={(e) => model.changePitcher(i, { person: e.target.value.trim() })}
                />
              </label>
              <button type="button" onClick={() => model.removePitcher(i)} aria-label={`投手 ${i + 1} を消す`}>
                消す
              </button>
            </div>
          ))}
          <datalist id="people">
            {settings.people.map((p) => (
              <option key={p.person} value={p.person}>
                {p.name}
              </option>
            ))}
          </datalist>
          <button type="button" onClick={model.addPitcher}>
            投手を足す
          </button>
          <p className={ui.sub}>
            同じ人が投げた試合には同じ目印を付けると、「全試合の傾向」でまとめて見られる。無ければ空のまま。
          </p>
        </>
      )}
    </section>
  );
}
