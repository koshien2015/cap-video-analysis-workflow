import { useEffect, type RefObject } from "react";

import type { PitchInput, SheetPitch } from "../../../../../shared/inputs";
import { Film } from "../../ui/Film";
import { useShownSec } from "../../ui/useFilm";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import type { ClipModel, ClipView } from "./useClip";

const SPEEDS = [1, 0.5, 0.25];
/** 文字を打つ所では、キーの操作を横取りしない */
export const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLSelectElement ||
  (target instanceof HTMLInputElement && target.type !== "checkbox" && target.type !== "range");

interface Props {
  game: string;
  pitch: SheetPitch;
  fps: number;
  video: RefObject<HTMLVideoElement | null>;
  clip: ClipModel;
  view: ClipView;
}

/** コマごとに描き直すのは、つまみだけにする。 */
function Slider({ video, clip, zero }: { video: Props["video"]; clip: ClipModel; zero: number | null }) {
  const shown = useShownSec(video);
  const sec = clip.missing ? clip.manual : (shown ?? 0);
  const text =
    zero === null ? `${sec.toFixed(2)}秒` : `リリース ${sec < zero ? "−" : "+"}${Math.abs(sec - zero).toFixed(2)}秒`;
  return (
    <div className={styles.slider}>
      <input
        type="range"
        min={0}
        max={clip.length}
        step={0.01}
        value={Math.min(sec, clip.length)}
        aria-label="再生の位置"
        aria-valuetext={text}
        onChange={(e) => clip.seek(Number(e.target.value))}
      />
      <output>{text}</output>
    </div>
  );
}

interface ViewerProps extends Props {
  release: number | null;
  /** 軌道の直しに切り替える */
  onFix: () => void;
  /** 今のコマで捕球したとする */
  onCatch: () => void;
}

export function Viewer({ game, pitch, fps, video, clip, view, release, onFix, onCatch }: ViewerProps) {
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      const actions: Record<string, () => void> = {
        r: clip.replay,
        z: view.toggleZoom,
        c: onCatch,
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
      <Film
        game={game}
        pitch={pitch.id}
        video={video}
        zoom={view.zoomed ? pitch.zoom : null}
        preload="auto"
        {...clip.events}
      />
      {clip.missing && <p role="alert">この球の映像がありません。</p>}
      <Slider video={video} clip={clip} zero={release === null ? null : (release - pitch.startFrame) / fps} />
      <div className={styles.tools}>
        <button type="button" disabled={clip.missing} onClick={clip.toggle}>
          {clip.playing ? "止める" : "再生"}
        </button>
        <button type="button" disabled={clip.missing} onClick={clip.replay}>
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
          <select value={view.speed} onChange={(e) => clip.setSpeed(Number(e.target.value))}>
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                {s}倍
              </option>
            ))}
          </select>
        </label>
        <label>
          <input type="checkbox" checked={view.zoomed} onChange={view.toggleZoom} /> 打者を拡大（Z）
        </label>
        <button type="button" onClick={onFix}>
          <kbd>T</kbd> 軌道を直す
        </button>
      </div>
    </section>
  );
}

interface ReleaseProps {
  clip: ClipModel;
  input: PitchInput;
  release: number | null;
  onRelease: (frame: number | null) => void;
}

/** ずれているときだけ使うので、ふだんは畳んでおく。 */
export function Release({ clip, input, release, onRelease }: ReleaseProps) {
  return (
    <details>
      <summary>
        リリース {release === null ? "自動では見つからなかった" : `${release} コマ目`}
        {release !== null && <span className={ui.sub}>{input.release === null ? "（自動）" : "（直した）"}</span>}
      </summary>
      <div className={styles.tools}>
        <button type="button" disabled={release === null} onClick={() => release !== null && clip.show(release)}>
          リリースのコマを見る
        </button>
        <button type="button" disabled={input.isPitch === false} onClick={() => onRelease(clip.now())}>
          今のコマに直す
        </button>
        {input.release !== null && (
          <button type="button" onClick={() => onRelease(null)}>
            自動に戻す
          </button>
        )}
      </div>
      <p className={ui.sub}>ずれているときだけ直す。投げる腕が前へ伸び切ったコマを選ぶ（拡大を外すと投手が見える）。</p>
    </details>
  );
}
