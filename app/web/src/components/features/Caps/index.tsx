import { useEffect } from "react";

import type { CapPitch, Caps as Sheet } from "../../../../../shared/caps";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import { Stage } from "./Stage";
import { Track } from "./Track";
import { useCaps, type CapsModel } from "./useCaps";

const SAVING = { none: "押すたびに保存します", saving: "保存しています…", saved: "保存しました" };
const MARKS = { 読んだ: " ✓", モデル: " ・", まだ: "" };

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLSelectElement || target instanceof HTMLInputElement;

function Frames({ pitch, model }: { pitch: CapPitch; model: CapsModel }) {
  return (
    <div className={styles.frames} role="group" aria-label="コマ">
      {pitch.frames.map((f) => {
        const point = model.points.find((p) => p.frame === f);
        const state = `${point ? " 位置あり" : ""}${point?.bounced ? " 床に着いた後" : ""}`;
        return (
          <button
            key={f}
            type="button"
            aria-pressed={f === model.frame}
            aria-label={`${f}${f === pitch.arrival ? " ベースに届くコマ" : ""}${state}`}
            onClick={() => model.show(f)}
          >
            {f === pitch.arrival && "★"}
            {f - (pitch.release ?? 0)}
            <span aria-hidden="true">{point ? (point.bounced ? " ▽" : " ●") : ""}</span>
          </button>
        );
      })}
    </div>
  );
}

function Reading({ sheet, pitch, model }: { sheet: Sheet; pitch: CapPitch; model: CapsModel }) {
  const { frame, src, point } = model;
  if (pitch.release === null) {
    return <p>リリースのコマが分からないので読めません。投球の画面で、リリースを決めてください。</p>;
  }
  if (!sheet.view || src === null || frame === null) {
    return <p>この球の画像がまだありません。「軌道を{sheet.tracked && "もう一度"}求める」を押してください。</p>;
  }
  return (
    <div className={styles.columns}>
      <div className={ui.stack}>
        <Frames pitch={pitch} model={model} />
        <Stage
          view={sheet.view}
          src={src}
          frame={frame}
          points={model.points}
          fromModel={model.fromModel}
          onPut={model.put}
        />
      </div>
      <section className={`${ui.card} ${styles.side}`} aria-label="読み取り">
        {pitch.moved && (
          <p role="alert">画像を切り出した後にリリースが直されています。軌道をもう一度求めると、コマがそろいます。</p>
        )}
        <p>キャップの真ん中を押すと、次のコマへ進む。見えないコマは飛ばす。打たれた後と捕られた後は押さない。</p>
        <p>{model.fromModel ? "今の位置はモデルが求めたもの。違うコマだけ押し直せばよい。" : model.lack}</p>
        {model.fromModel && model.lack && <p>{model.lack}</p>}
        <div className={ui.row}>
          <button type="button" onClick={() => model.step(-1)} aria-label="前のコマ">
            <kbd>←</kbd>
          </button>
          <button type="button" onClick={() => model.step(1)} aria-label="次のコマ">
            <kbd>→</kbd>
          </button>
          <button type="button" disabled={!point} onClick={model.erase}>
            <kbd>X</kbd> このコマを消す
          </button>
          <button
            type="button"
            disabled={!point}
            aria-pressed={point !== null && model.bounce === frame}
            onClick={model.toggleBounce}
          >
            <kbd>B</kbd> ここで床に着いた
          </button>
          {model.isRead && (
            <button type="button" onClick={model.forget}>
              {pitch.auto.length ? "モデルの位置に戻す" : "この球を消す"}
            </button>
          )}
        </div>
        <p className={ui.sub}>
          数字はリリースからのコマ数。★はベースに届くとみなすコマで、ここの位置がコースになる。● は位置あり、▽
          は床に着いた後。
        </p>
      </section>
    </div>
  );
}

export function Caps({ gameId, pitchId }: { gameId: string; pitchId: string | null }) {
  const model = useCaps(gameId, pitchId);
  const { sheet, pitch } = model;

  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      const actions: Record<string, () => void> = {
        ArrowLeft: () => model.step(-1),
        ArrowRight: () => model.step(1),
        n: () => model.open(model.next),
        p: () => model.open(model.previous),
        u: () => model.open(model.unread),
        x: () => model.point && model.erase(),
        b: () => model.point && model.toggleBounce(),
      };
      const action = actions[e.key];
      if (!action) return;
      e.preventDefault();
      action();
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  return (
    <div className={ui.page}>
      <h1 className={styles.title}>{gameId} のキャップ</h1>
      {model.error && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>{model.error}</p>
          <button type="button" onClick={model.reload}>
            もう一度読み込む
          </button>
        </div>
      )}
      {!sheet && !model.error && <p role="status">読み込んでいます…</p>}
      {sheet && <Track gameId={gameId} sheet={sheet} model={model} />}
      {sheet && !pitch && <p>投球がまだありません。</p>}
      {sheet && pitch && (
        <>
          <div className={ui.row}>
            <button
              type="button"
              disabled={!model.previous || !!model.failure}
              onClick={() => model.open(model.previous)}
            >
              <kbd>P</kbd> 前の球
            </button>
            <button type="button" disabled={!model.next || !!model.failure} onClick={() => model.open(model.next)}>
              <kbd>N</kbd> 次の球
            </button>
            <button type="button" disabled={!model.unread || !!model.failure} onClick={() => model.open(model.unread)}>
              <kbd>U</kbd> 次の決まっていない球
            </button>
            <strong>{pitch.id}</strong>
            <span>{model.place}</span>
            <span className={ui.sub}>決まっていない球 {model.rest}</span>
            {!model.failure && (
              <span role="status" className={ui.sub}>
                {SAVING[model.saving]}
              </span>
            )}
          </div>
          {model.failure && (
            <div role="alert" className={`${ui.card} ${ui.alert}`}>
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
          <Reading sheet={sheet} pitch={pitch} model={model} />
          <nav aria-label="球の一覧" className={styles.list}>
            {model.list.map((p) => (
              <button
                key={p.id}
                type="button"
                data-state={p.state}
                aria-current={p.now ? "true" : undefined}
                aria-label={`${p.number} ${p.state}`}
                disabled={!!model.failure}
                onClick={() => model.open(p.id)}
              >
                {p.number}
                <span aria-hidden="true">{MARKS[p.state]}</span>
              </button>
            ))}
          </nav>
          <p className={ui.sub}>✓ は人が読んだ球、・ はモデルが求めた球。印の無い球は、まだ決まっていない。</p>
        </>
      )}
    </div>
  );
}
