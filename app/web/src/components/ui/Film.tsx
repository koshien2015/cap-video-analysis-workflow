import { useRef, useState, type RefObject, type VideoHTMLAttributes } from "react";

import type { Joints, Motion } from "../../../../shared/motion";
import { videoSrc } from "../../lib/api";
import { frameAt } from "../../lib/clip";
import { tall } from "../../lib/tall";
import { setupHref } from "../../useRoute";
import styles from "./Film.module.css";
import { BONES } from "./PoseStage";
import { useLayers, useMotion, useShownSec, type Layer } from "./useFilm";

interface Props extends VideoHTMLAttributes<HTMLVideoElement> {
  game: string;
  pitch: string;
  video?: RefObject<HTMLVideoElement | null>;
  /** 拡大するときの中心（%） */
  zoom?: readonly [number, number] | null;
}

type Size = readonly [number, number];
/** 位置は画素の中心を整数とするので、図の上では半分ずらす */
const HALF = 0.5;

/** 1球の映像に、骨格とキャップの軌道を重ねる。球を変えるときは key で作り直す。 */
export function Film({ game, pitch, video, zoom = null, onLoadedMetadata, ...rest }: Props) {
  const own = useRef<HTMLVideoElement>(null);
  const film = video ?? own;
  const [size, setSize] = useState<Size | null>(null);
  const { motion, error } = useMotion(game, pitch);
  const { layers, toggle } = useLayers();
  const usable: Record<Layer, boolean> = {
    pose: motion !== null && !motion.burned,
    cap: motion !== null && motion.cap.length > 0,
  };
  const choice = (layer: Layer, label: string) => (
    <label data-off={!usable[layer] || undefined}>
      <input
        type="checkbox"
        checked={usable[layer] && layers[layer]}
        disabled={!usable[layer]}
        onChange={() => toggle(layer)}
      />{" "}
      {label}
    </label>
  );
  return (
    <>
      <div className={styles.frame}>
        <div
          className={styles.film}
          {...tall(size, zoom ? { transformOrigin: `${zoom[0]}% ${zoom[1]}%`, transform: "scale(3)" } : undefined)}
        >
          <video
            ref={film}
            src={videoSrc(game, pitch)}
            muted
            playsInline
            // 全画面にすると、重ねた図が付いてこない
            controlsList="nofullscreen"
            disablePictureInPicture
            aria-label={`${pitch} の映像`}
            {...rest}
            onLoadedMetadata={(e) => {
              setSize([e.currentTarget.videoWidth, e.currentTarget.videoHeight]);
              onLoadedMetadata?.(e);
            }}
          />
          {motion && size && (
            <Overlay
              video={film}
              motion={motion}
              size={size}
              pose={usable.pose && layers.pose}
              cap={usable.cap && layers.cap}
            />
          )}
        </div>
      </div>
      <div className={styles.layers}>
        {choice("pose", "骨格")}
        {choice("cap", motion?.capFrom === "model" ? "キャップの軌道（モデル）" : "キャップの軌道")}
      </div>
      {error && <p className={styles.note}>骨格と軌道を出せません。{error}</p>}
      {motion?.burned && (
        <p className={styles.note}>
          骨格を描き込んだ前の版の動画です。<a href={setupHref(game)}>撮影範囲の画面</a>
          で続きから解析すると、骨格を消せるようになります。
        </p>
      )}
    </>
  );
}

interface OverlayProps {
  video: RefObject<HTMLVideoElement | null>;
  motion: Motion;
  size: Size;
  pose: boolean;
  cap: boolean;
}

/** コマごとに描き直すのは、ここだけにする。 */
function Overlay({ video, motion, size: [width, height], pose, cap }: OverlayProps) {
  const sec = useShownSec(video);
  if (sec === null) return null;
  const { start, fps, pitcher, batter } = motion;
  const frame = frameAt(sec, fps, { startFrame: start, endFrame: start + pitcher.length });
  const unit = Math.max(width, height) / 960;
  const seen = cap ? motion.cap.filter((p) => p.frame <= frame) : [];
  const now = seen.at(-1);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} data-frame={frame} aria-hidden="true">
      {pose && <Body joints={pitcher[frame - start]} unit={unit} className={styles.pitcher} />}
      {pose && <Body joints={batter[frame - start]} unit={unit} className={styles.batter} />}
      {now && (
        <g className={styles.cap} strokeWidth={1.2 * unit}>
          <polyline points={seen.map((p) => `${p.x + HALF},${p.y + HALF}`).join(" ")} strokeOpacity={0.7} />
          {seen.map((p) => (
            // 今の位置は、キャップを隠さない大きさの輪で囲む
            <circle key={p.frame} cx={p.x + HALF} cy={p.y + HALF} r={(p.frame === frame ? 7 : 1.6) * unit} />
          ))}
        </g>
      )}
    </svg>
  );
}

function Body({
  joints,
  unit,
  className,
}: {
  joints: Joints | null | undefined;
  unit: number;
  className: string | undefined;
}) {
  if (!joints) return null;
  return (
    <g className={className} stroke="currentColor" fill="currentColor" strokeWidth={1.5 * unit} strokeLinecap="round">
      {BONES.map(([a, b]) => {
        const [from, to] = [joints[a], joints[b]];
        return from && to ? <line key={`${a}-${b}`} x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} /> : null;
      })}
      {joints.map((q, i) => q && <circle key={i} cx={q[0]} cy={q[1]} r={2 * unit} stroke="none" />)}
    </g>
  );
}
