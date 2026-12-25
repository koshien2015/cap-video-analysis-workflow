import type { MouseEvent } from "react";

import type { CapPoint, CapSheet } from "../../../../../shared/caps";
import styles from "./caps.module.css";

interface Props {
  view: NonNullable<CapSheet["view"]>;
  src: string;
  frame: number;
  points: CapPoint[];
  fromModel: boolean;
  onPut: (x: number, y: number) => void;
}

const HALF = 0.5;
const round = (n: number) => Math.round(n * 10) / 10;

/** ベース付近の拡大。座標は元の動画の px で、画素の中心を整数とする（図の上では 0.5 ずれる）。 */
export function CapStage({ view, src, frame, points, fromModel, onPut }: Props) {
  const [left, top, width, height] = view;
  const press = (e: MouseEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    onPut(
      round(left + ((e.clientX - box.left) / box.width) * width - HALF),
      round(top + ((e.clientY - box.top) / box.height) * height - HALF),
    );
  };
  const now = points.find((p) => p.frame === frame);
  const size = width / 45;
  return (
    <svg
      className={styles.stage}
      viewBox={view.join(" ")}
      role="img"
      aria-label={`${frame} コマ目のベース付近`}
      data-testid="stage"
      onClick={press}
    >
      <image href={src} x={left} y={top} width={width} height={height} />
      <polyline
        points={points.map((p) => `${p.x + HALF},${p.y + HALF}`).join(" ")}
        data-model={fromModel || undefined}
      />
      {points
        .filter((p) => p !== now)
        .map((p) => (
          <circle key={p.frame} cx={p.x + HALF} cy={p.y + HALF} r={width / 250} />
        ))}
      {now && (
        // 真ん中を隠さない
        <circle className={styles.now} cx={now.x + HALF} cy={now.y + HALF} r={size} />
      )}
    </svg>
  );
}
