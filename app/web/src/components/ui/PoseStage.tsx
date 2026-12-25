import { useMemo } from "react";

import type { Frame } from "../../../../shared/analysis";
import styles from "./Pose.module.css";

export interface PoseLayer {
  key: string;
  frames: Frame[];
  color: string;
  /** 選んだ球を目立たせるために薄くする */
  faint?: boolean;
}

// prettier-ignore
export const BONES: [number, number][] = [
  [5, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12], [11, 12], [11, 13], [13, 15], [12, 14], [14, 16], [0, 5], [0, 6],
];
const MARGIN = 20;
/** これより離れた時刻のコマは、その時刻の姿勢として出さない（秒） */
const NEAR_SEC = 0.05;

export function frameAt(frames: Frame[], t: number): Frame | null {
  let best: Frame | null = null;
  for (const f of frames) if (!best || Math.abs(f[0] - t) < Math.abs(best[0] - t)) best = f;
  return best && Math.abs(best[0] - t) <= NEAR_SEC ? best : null;
}

/** 骨格を重ねて出す。cap は [秒, 横, 縦] で、t までの分を点で出す。 */
export function PoseStage({
  layers,
  t,
  cap = [],
  label,
}: {
  layers: PoseLayer[];
  t: number;
  cap?: [number, number, number][];
  label: string;
}) {
  const box = useMemo(() => {
    const seen = [
      ...layers.flatMap((l) => l.frames.flatMap(([, joints]) => joints.filter((q) => q !== null))),
      ...cap.map(([, x, y]): [number, number] => [x, y]),
    ];
    if (!seen.length) return null;
    const xs = seen.map(([x]) => x);
    const ys = seen.map(([, y]) => y);
    const left = Math.min(...xs) - MARGIN;
    const top = Math.min(...ys) - MARGIN;
    return { left, top, width: Math.max(...xs) + MARGIN - left, height: Math.max(...ys) + MARGIN - top };
  }, [layers, cap]);
  if (!box) return <p className={styles.empty}>骨格がありません</p>;
  const unit = Math.max(box.width, box.height) / 400;
  return (
    <svg
      viewBox={`${box.left} ${box.top} ${box.width} ${box.height}`}
      className={styles.stage}
      role="img"
      aria-label={label}
    >
      {layers.map((layer) => {
        const joints = frameAt(layer.frames, t)?.[1];
        if (!joints) return null;
        return (
          <g
            key={layer.key}
            opacity={layer.faint ? 0.25 : 1}
            stroke={layer.color}
            fill={layer.color}
            strokeLinecap="round"
            strokeWidth={3 * unit}
          >
            {BONES.map(([a, b]) => {
              const [from, to] = [joints[a], joints[b]];
              return from && to ? <line key={`${a}-${b}`} x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} /> : null;
            })}
            {joints.map((q, i) => q && <circle key={i} cx={q[0]} cy={q[1]} r={2.4 * unit} stroke="none" />)}
          </g>
        );
      })}
      {cap
        .filter(([at]) => at <= t + 0.001)
        .map(([at, x, y]) => (
          <circle key={at} cx={x} cy={y} r={3.6 * unit} className={styles.cap} strokeWidth={unit} />
        ))}
    </svg>
  );
}
