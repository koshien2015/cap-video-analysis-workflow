import type { MarkStyle, Shape } from "../../lib/pitches";

const PATHS: Record<Exclude<Shape, "circle">, string> = {
  diamond: "M0-6.6 6.6 0 0 6.6-6.6 0z",
  triangle: "M0 6.4-6.4-5H6.4z",
  square: "M-4.8-4.8h9.6v9.6h-9.6z",
  cross: "M-5.5-2.5h3v-3h5v3h3v5h-3v3h-5v-3h-3z",
};

/** 図の中の点。中心が 0, 0。 */
export function MarkPath({ style, className }: { style: MarkStyle; className?: string }) {
  if (style.shape === "circle") return <circle r="5.4" fill={style.color} className={className} />;
  return <path d={PATHS[style.shape]} fill={style.color} className={className} />;
}

/** 文の中に置く小さな印。名前は隣の文字で示す。 */
export function Mark({ style }: { style: MarkStyle }) {
  return (
    <svg viewBox="-8 -8 16 16" width="14" height="14" aria-hidden="true" style={{ verticalAlign: "-2px" }}>
      <MarkPath style={style} />
    </svg>
  );
}
