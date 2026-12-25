import { useEffect } from "react";

import { gameHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import { Clip, isTyping } from "./Clip";
import styles from "./index.module.css";
import { InputPanel } from "./InputPanel";
import { usePitchInputs } from "./usePitchInputs";

const SAVING = { none: "選ぶたびに保存します", saving: "保存しています…", saved: "保存しました" };

export function PitchInputs({ gameId, pitchId }: { gameId: string; pitchId: string | null }) {
  const model = usePitchInputs(gameId, pitchId);
  const { sheet, pitch } = model;

  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "n") model.open(model.next);
      else if (e.key === "p") model.open(model.previous);
      else if (e.key === "0") model.setPitch(false);
      else {
        const outcome = sheet?.outcomes[Number(e.key) - 1];
        if (outcome) model.setOutcome(outcome.key);
      }
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  return (
    <div className={ui.page}>
      <div className={styles.head}>
        <h1>{gameId} の投球の確認と入力</h1>
        <a href={gameHref(gameId)}>分析を見る</a>
      </div>
      {model.error && (
        <div role="alert" className={`${ui.card} ${styles.alert}`}>
          <p>{model.error}</p>
          <button type="button" onClick={model.reload}>
            もう一度読み込む
          </button>
        </div>
      )}
      {!sheet && !model.error && <p role="status">読み込んでいます…</p>}
      {sheet && !pitch && <p>この動画からは、投球の候補が見つかっていません。</p>}
      {sheet && pitch && (
        <>
          <div className={styles.bar}>
            <button
              type="button"
              disabled={!model.previous || model.blocked}
              onClick={() => model.open(model.previous)}
            >
              <kbd>P</kbd> 前の球
            </button>
            <button type="button" disabled={!model.next || model.blocked} onClick={() => model.open(model.next)}>
              <kbd>N</kbd> 次の球
            </button>
            <strong>{pitch.id}</strong>
            <span>{model.place}</span>
            <span className={ui.sub}>
              確認 {model.progress.confirmed}、残り {model.progress.rest}
            </span>
            {!model.failure && (
              <span role="status" className={styles.saving}>
                {SAVING[model.saving]}
              </span>
            )}
          </div>
          {model.failure && (
            <div role="alert" className={`${ui.card} ${styles.alert}`}>
              <p>
                <strong>保存できていません。</strong> {model.failure}
              </p>
              <button type="button" onClick={model.retry}>
                もう一度保存する
              </button>{" "}
              <button type="button" onClick={model.reload}>
                直しを捨てて読み直す
              </button>
            </div>
          )}
          <div className={styles.columns}>
            <Clip
              key={pitch.id}
              game={gameId}
              pitch={pitch}
              fps={sheet.fps}
              input={model.input}
              onRelease={model.setRelease}
            />
            <InputPanel model={model} sheet={sheet} />
          </div>
          <nav aria-label="球の一覧" className={styles.list}>
            {model.list.map((p) => (
              <button
                key={p.id}
                type="button"
                data-state={p.state}
                aria-current={p.now ? "true" : undefined}
                aria-label={`${p.number} ${p.state}`}
                disabled={model.blocked}
                onClick={() => model.open(p.id)}
              >
                {p.number}
                <span aria-hidden="true">{p.state === "入力済み" ? " ✓" : p.state === "投球ではない" ? " −" : ""}</span>
              </button>
            ))}
          </nav>
          <p className={ui.sub}>✓ は入力済み、− は投球ではない区間。印の無い球が残り。</p>
        </>
      )}
    </div>
  );
}
