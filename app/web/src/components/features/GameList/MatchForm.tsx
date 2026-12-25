import type { Games, Match } from "../../../../../shared/contract";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import { useMatchForm } from "./useMatchForm";

interface Props {
  match: Match;
  matches: Match[];
  onSaved: (games: Games) => void;
  onCancel: () => void;
}

export function MatchForm({ match, matches, onSaved, onCancel }: Props) {
  const { form, error, ready, venues, others, change, add, remove, raise, submit } = useMatchForm(
    match,
    matches,
    onSaved,
  );
  return (
    <form
      className={styles.form}
      aria-label={`${match.name} を直す`}
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) void submit();
      }}
    >
      <div className={ui.row}>
        <label className={ui.field}>
          試合の名前
          <input value={form.name} maxLength={60} required onChange={(e) => change({ name: e.target.value })} />
        </label>
        <label className={ui.field}>
          日付
          <input type="date" value={form.playedOn} onChange={(e) => change({ playedOn: e.target.value })} />
        </label>
        <label className={ui.field}>
          会場
          <input value={form.venue} maxLength={100} list="venues" onChange={(e) => change({ venue: e.target.value })} />
        </label>
        <datalist id="venues">
          {venues.map((venue) => (
            <option key={venue} value={venue} />
          ))}
        </datalist>
      </div>
      <ol className={styles.videos} aria-label="この試合の映像（撮った順）">
        {form.videos.map((id, i) => (
          <li key={id}>
            {id}{" "}
            <button type="button" disabled={i === 0} aria-label={`${id} を前へ`} onClick={() => raise(id)}>
              ↑ 前へ
            </button>{" "}
            <button
              type="button"
              disabled={form.videos.length === 1}
              aria-label={`${id} を別の試合にする`}
              onClick={() => remove(id)}
            >
              別の試合にする
            </button>
          </li>
        ))}
      </ol>
      {others.length > 0 && (
        <label className={ui.field}>
          同じ試合の映像を加える
          <select value="" onChange={(e) => add(e.target.value)}>
            <option value="">選ぶ</option>
            {others.map((id) => (
              <option key={id} value={id}>
                {id}
              </option>
            ))}
          </select>
        </label>
      )}
      {error && <p role="alert">保存できませんでした。{error}</p>}
      <div className={ui.row}>
        <button type="submit" className={ui.primary} disabled={!ready}>
          保存する
        </button>
        <button type="button" onClick={onCancel}>
          やめる
        </button>
      </div>
    </form>
  );
}
