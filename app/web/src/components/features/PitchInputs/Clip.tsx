import { useEffect, useRef } from "react";

import type { PitchInput, SheetPitch } from "../../../../../shared/inputs";
import { videoSrc } from "../../../lib/api";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import { useClip } from "./useClip";

interface Props {
  game: string;
  pitch: SheetPitch;
  fps: number;
  input: PitchInput;
  onRelease: (frame: number | null) => void;
}

const SPEEDS = [1, 0.5, 0.25];
/** 文字を打つ所では、キーの操作を横取りしない */
export const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLSelectElement || (target instanceof HTMLInputElement && target.type !== "checkbox");

export function Clip({ game, pitch, fps, input, onRelease }: Props) {
  const video = useRef<HTMLVideoElement>(null);
  const release = input.release ?? pitch.release;
  const clip = useClip(video, pitch, fps, release);

  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      const actions: Record<string, () => void> = {
        r: clip.replay,
        z: clip.toggleZoom,
        ArrowLeft: () => clip.step(-1),
        ArrowRight: () => clip.step(1),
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
    <section className={ui.card} aria-label="映像">
      <div className={styles.frame}>
        <video
          ref={video}
          src={videoSrc(game, pitch.id)}
          muted
          playsInline
          preload="auto"
          aria-label={`${pitch.id} の映像`}
          style={{
            transformOrigin: `${pitch.zoom[0]}% ${pitch.zoom[1]}%`,
            transform: clip.zoomed ? "scale(3)" : undefined,
          }}
          onLoadedMetadata={clip.load}
          onTimeUpdate={clip.read}
          onSeeked={clip.read}
          onError={clip.lose}
        />
      </div>
      {clip.missing && <p role="alert">この球の映像がありません。</p>}
      <div className={styles.tools}>
        <button type="button" onClick={clip.replay}>
          <kbd>R</kbd> もう一度
        </button>
        <button type="button" onClick={() => clip.step(-1)} aria-label="1コマ戻す">
          <kbd>←</kbd>
        </button>
        <button type="button" onClick={() => clip.step(1)} aria-label="1コマ進める">
          <kbd>→</kbd>
        </button>
        <label>
          速さ{" "}
          <select value={clip.speed} onChange={(e) => clip.setSpeed(Number(e.target.value))}>
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                {s}倍
              </option>
            ))}
          </select>
        </label>
        <label>
          <input type="checkbox" checked={clip.zoomed} onChange={clip.toggleZoom} /> 打者を拡大（Z）
        </label>
      </div>
      <h2>リリース</h2>
      <p className={styles.release}>
        {release === null ? "自動では見つからなかった" : `${release} コマ目`}
        {release !== null && <span className={ui.sub}>{input.release === null ? "（自動）" : "（直した）"}</span>}{" "}
        <span className={ui.sub}>今のコマ {clip.frame}</span>
      </p>
      <div className={styles.tools}>
        <button type="button" disabled={release === null} onClick={clip.showRelease}>
          リリースのコマを見る
        </button>
        <button type="button" disabled={input.isPitch === false} onClick={() => onRelease(clip.read())}>
          今のコマに直す
        </button>
        {input.release !== null && (
          <button type="button" onClick={() => onRelease(null)}>
            自動に戻す
          </button>
        )}
      </div>
      <p className={ui.sub}>ずれているときだけ直す。投げる腕が前へ伸び切ったコマを選ぶ（拡大を外すと投手が見える）。</p>
    </section>
  );
}
