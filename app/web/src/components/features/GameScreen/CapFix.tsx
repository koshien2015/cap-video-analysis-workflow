import { useEffect } from "react";

import type { CapPitch, CapSheet } from "../../../../../shared/caps";
import ui from "../../ui/ui.module.css";
import { CapStage } from "./CapStage";
import { CapTrack } from "./CapTrack";
import styles from "./caps.module.css";
import { isAside, keyOf, type Ball } from "./list";
import { useCapReading, type CapReading } from "./useCapReading";
import type { ScreenModel } from "./useGameScreen";
import { isTyping } from "./Viewer";

function Frames({ pitch, reading }: { pitch: CapPitch; reading: CapReading }) {
  return (
    <div className={styles.frames} role="group" aria-label="コマ">
      {pitch.frames.map((f) => {
        const point = reading.points.find((p) => p.frame === f);
        const state = `${point ? " 位置あり" : ""}${point?.bounced ? " 床に着いた後" : ""}`;
        return (
          <button
            key={f}
            type="button"
            aria-pressed={f === reading.frame}
            aria-label={`${f}${f === pitch.arrival ? " ベースに届くコマ" : ""}${state}`}
            onClick={() => reading.show(f)}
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

function Reading({ sheet, pitch, ball, model }: { sheet: CapSheet; pitch: CapPitch; ball: Ball; model: ScreenModel }) {
  const reading = useCapReading(model.caps, pitch, sheet.extend, ball);
  const { frame, src, point } = reading;

  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      const actions: Record<string, () => void> = {
        ArrowLeft: () => reading.step(-1),
        ArrowRight: () => reading.step(1),
        x: () => point && reading.erase(),
        b: () => point && reading.toggleBounce(),
      };
      const action = actions[e.key];
      if (!action) return;
      e.preventDefault();
      action();
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  if (pitch.release === null)
    return <p>リリースのコマが分からないので読めません。動画に戻って、リリースを決めてください。</p>;
  if (!sheet.view || src === null || frame === null)
    return <p>この球の画像がまだありません。「軌道を{sheet.tracked && "もう一度"}求める」を押してください。</p>;
  return (
    <>
      {pitch.moved && (
        <p role="alert">画像を切り出した後にリリースが直されています。軌道をもう一度求めると、コマがそろいます。</p>
      )}
      <Frames pitch={pitch} reading={reading} />
      <CapStage
        view={sheet.view}
        src={src}
        frame={frame}
        points={reading.points}
        fromModel={reading.fromModel}
        onPut={reading.put}
      />
      <div className={ui.row}>
        <button type="button" onClick={() => reading.step(-1)} aria-label="前のコマ">
          <kbd>←</kbd>
        </button>
        <button type="button" onClick={() => reading.step(1)} aria-label="次のコマ">
          <kbd>→</kbd>
        </button>
        <button type="button" disabled={!point} onClick={reading.erase}>
          <kbd>X</kbd> このコマを消す
        </button>
        <button
          type="button"
          disabled={!point}
          aria-pressed={point !== null && reading.bounce === frame}
          onClick={reading.toggleBounce}
        >
          <kbd>B</kbd> ここで床に着いた
        </button>
        {reading.isRead && (
          <button type="button" onClick={reading.forget}>
            {pitch.auto.length ? "モデルの位置に戻す" : "この球を消す"}
          </button>
        )}
      </div>
      <p>{reading.fromModel ? "今の位置はモデルが求めたもの。違うコマだけ押し直せばよい。" : reading.lack}</p>
      {reading.fromModel && reading.lack && <p>{reading.lack}</p>}
      <p className={ui.sub}>
        キャップの真ん中を押すと、次のコマへ進む。見えないコマは飛ばす。打たれた後と捕られた後は押さない。数字はリリースからのコマ数、★はベースに届くとみなすコマ、●
        は位置あり、▽ は床に着いた後。
      </p>
    </>
  );
}

/** 動画の代わりに、ベース付近の拡大画像でキャップの位置を直す所。 */
export function CapFix({ model, ball }: { model: ScreenModel; ball: Ball }) {
  const { caps } = model;
  const { sheet } = caps;
  const pitch = sheet?.pitches.find((p) => p.id === ball.id);
  const next = caps.left.find((id) => id > ball.id) ?? caps.left.find((id) => id !== ball.id);
  const toNext = () => next && model.pick(keyOf(ball.video, next));

  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (e.key === "u" && !isTyping(e.target) && !e.metaKey && !e.ctrlKey && !e.altKey) toNext();
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  return (
    <section className={`${ui.card} ${styles.fix}`} aria-label="軌道の直し">
      <div className={ui.row}>
        <button type="button" onClick={model.toggleFixing}>
          <kbd>T</kbd> 動画に戻る
        </button>
        <button type="button" disabled={!next || model.blocked} onClick={toNext}>
          <kbd>U</kbd> 次の決まっていない球（{caps.left.length}）
        </button>
      </div>
      {caps.error && (
        <div role="alert">
          <p>{caps.error}</p>
          <button type="button" onClick={caps.reload}>
            もう一度読み込む
          </button>
        </div>
      )}
      {!sheet && !caps.error && <p role="status">読み込んでいます…</p>}
      {sheet && pitch && <Reading sheet={sheet} pitch={pitch} ball={ball} model={model} />}
      {sheet && !pitch && (
        <p>{isAside(ball) ? "投球ではない区間と投球練習の軌道は読みません。" : "投球と決めた球だけ読めます。"}</p>
      )}
      {sheet && <CapTrack gameId={ball.video} sheet={sheet} model={caps} />}
    </section>
  );
}
