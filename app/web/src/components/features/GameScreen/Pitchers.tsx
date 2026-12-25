import { useState } from "react";

import type { PitcherRow } from "../../../../../shared/setup";
import ui from "../../ui/ui.module.css";
import { useGameSetup, type SetupModel } from "../GameSetup/useGameSetup";
import styles from "./index.module.css";

const TEAMS: { value: PitcherRow["team"]; label: string }[] = [
  { value: "", label: "決めない" },
  { value: "own", label: "自チーム" },
  { value: "opponent", label: "相手" },
];

function Rows({ model, video }: { model: SetupModel; video: string }) {
  const { settings, draft } = model;
  if (!settings || !draft) return null;
  const people = `people ${video}`;
  return (
    <>
      {draft.pitchers.map((row, i) => (
        <div key={i} className={styles.form} role="group" aria-label={`投手 ${i + 1}`}>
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
              list={people}
              onChange={(e) => model.changePitcher(i, { person: e.target.value.trim() })}
            />
          </label>
          <button type="button" onClick={() => model.removePitcher(i)} aria-label={`投手 ${i + 1} を消す`}>
            消す
          </button>
        </div>
      ))}
      <datalist id={people}>
        {settings.people.map((p) => (
          <option key={p.person} value={p.person}>
            {p.name}
          </option>
        ))}
      </datalist>
    </>
  );
}

function Editor({ video, onSaved }: { video: string; onSaved: () => void }) {
  const model = useGameSetup(video);
  const { settings, state, dirty, warnings, failure, error } = model;
  const save = async (agreed: boolean) => {
    if (await model.save(agreed)) onSaved();
  };
  if (!settings) return error ? <p role="alert">{error}</p> : <p role="status">読み込んでいます…</p>;
  return (
    <>
      <p className={ui.sub}>投手が替わるたびに1人足す。</p>
      <Rows model={model} video={video} />
      {failure && (
        <div role="alert">
          <p>
            <strong>保存できていません。</strong> {failure}
          </p>
          <button type="button" onClick={model.reload}>
            直しを捨てて読み直す
          </button>
        </div>
      )}
      {warnings.length > 0 && (
        <div role="alert">
          {warnings.map((text) => (
            <p key={text}>{text}</p>
          ))}
        </div>
      )}
      <div className={styles.tools}>
        <button type="button" onClick={model.addPitcher}>
          投手を足す
        </button>
        <button
          type="button"
          className={ui.primary}
          disabled={!dirty || state === "saving"}
          onClick={() => void save(warnings.length > 0)}
        >
          {warnings.length ? "このまま投手を保存する" : "投手を保存する"}
        </button>
        <span role="status" className={ui.sub}>
          {state === "saving" ? "保存しています…" : state === "saved" && !dirty ? "投手を保存しました" : ""}
        </span>
      </div>
      <p className={ui.sub}>
        同じ人が投げた試合には同じ目印を付けると、「全試合の傾向」でまとめて見られる。無ければ空のまま。
      </p>
    </>
  );
}

/** 1本の映像の投手。開くまでは読み込まず、開いた後は、畳んでも直しかけを残す。 */
export function Pitchers({ video, onSaved }: { video: string; onSaved: () => void }) {
  const [opened, setOpened] = useState(false);
  return (
    <details className={styles.tool} onToggle={(e) => e.currentTarget.open && setOpened(true)}>
      <summary>投手</summary>
      {opened && <Editor video={video} onSaved={onSaved} />}
    </details>
  );
}
