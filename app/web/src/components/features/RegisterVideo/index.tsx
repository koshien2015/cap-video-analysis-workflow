import ui from "../../ui/ui.module.css";
import { VideoPicker } from "../../ui/VideoPicker";
import styles from "./index.module.css";
import { useRegisterVideo } from "./useRegisterVideo";

export function RegisterVideo({ match }: { match: string | null }) {
  const { form, sources, venues, error, sending, ready, pick, setName, change, submit } = useRegisterVideo(match);
  return (
    <form
      className={ui.page}
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) void submit();
      }}
    >
      <h1 className={styles.title}>{form.add ? `${form.match} に映像を足す` : "動画を登録"}</h1>
      <section className={ui.card}>
        <h2>動画</h2>
        <VideoPicker path={form.path} onPick={pick} />
        <p className={ui.sub}>動画はコピーしません。今の場所のまま使うので、登録した後も消さないでください。</p>
      </section>
      <section className={ui.card}>
        <h2>{form.add ? "撮影範囲" : "試合と撮影範囲"}</h2>
        <div className={styles.fields}>
          {!form.add && (
            <>
              <label className={ui.field}>
                試合の名前
                <input value={form.match} maxLength={60} required onChange={(e) => setName(e.target.value)} />
              </label>
              <label className={ui.field}>
                日付
                <input type="date" value={form.playedOn} onChange={(e) => change({ playedOn: e.target.value })} />
              </label>
              <label className={ui.field}>
                会場
                <input
                  value={form.venue}
                  maxLength={100}
                  list="venues"
                  onChange={(e) => change({ venue: e.target.value })}
                />
              </label>
              <datalist id="venues">
                {venues.map((venue) => (
                  <option key={venue} value={venue} />
                ))}
              </datalist>
            </>
          )}
          <label className={ui.field}>
            位置の設定
            <select value={form.copyFrom} onChange={(e) => change({ copyFrom: e.target.value })}>
              <option value="">新しく決める</option>
              {sources.map(({ id, label }) => (
                <option key={id} value={id}>
                  {label} から写す
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className={ui.sub}>同じ会場で同じ位置から撮った映像があれば、写してから少し直すのが早いです。</p>
      </section>
      {error && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>登録できませんでした。{error}</p>
        </div>
      )}
      <div className={ui.row}>
        <button type="submit" className={ui.primary} disabled={!ready}>
          {sending ? "動画を確かめています…" : "登録して位置を決める"}
        </button>
        <a href="#/">やめる</a>
      </div>
    </form>
  );
}
