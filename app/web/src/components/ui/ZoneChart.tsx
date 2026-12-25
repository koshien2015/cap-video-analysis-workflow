import { useState } from "react";

import type { MarkStyle } from "../../lib/pitches";
import { MarkPath } from "./Mark";
import styles from "./ZonePanel.module.css";

export interface ZonePoint {
  key: string;
  course: [number, number];
  style: MarkStyle;
  label: string;
  /** 点の横に出す番号 */
  tag?: string;
}

/** 1球の軌道。[秒, 左右, 高さ] */
export type Curve = [number, number, number][];

interface Props {
  points: ZonePoint[];
  zone: [number, number] | null;
  curves?: { key: string; curve: Curve }[];
  /** 投げた順に結ぶ線。両端の点の key */
  links?: [string, string][];
  selected?: string;
  label: string;
  hint?: string;
  onPick?: (key: string) => void;
}

const WIDTH = 400;
const TOP = 10;
const FLOOR = 62;
/** ホームベースの幅の半分（m） */
const HALF_PLATE = 0.216;
const THIRDS = [1 / 3, 2 / 3];
/** 手元の太さと、ベースでの太さ。投手側から見て遠ざかるので細くする */
const NEAR = 9;
const FAR = 3;

/** 折れ線を、手元が太く先が細い帯にする。 */
function ribbon(line: [number, number][]): string {
  const sides = line.map(([x, y], i) => {
    const [ax, ay] = line[Math.max(0, i - 1)] ?? [x, y];
    const [bx, by] = line[Math.min(line.length - 1, i + 1)] ?? [x, y];
    const length = Math.hypot(bx - ax, by - ay) || 1;
    const half = (NEAR + ((FAR - NEAR) * i) / Math.max(1, line.length - 1)) / 2;
    const [dx, dy] = [(-(by - ay) / length) * half, ((bx - ax) / length) * half];
    return { left: `${x + dx} ${y + dy}`, right: `${x - dx} ${y - dy}` };
  });
  return `M${[...sides.map((s) => s.left), ...sides.map((s) => s.right).reverse()].join("L")}Z`;
}

/** 投手側から見たベース上の図（m）。はみ出す球は端に寄せず、描く範囲を広げる。 */
export function ZoneChart({ points, zone, curves = [], links = [], selected, label, hint = "", onPick }: Props) {
  const [active, setActive] = useState("");
  const places = [
    ...points.map((p) => p.course),
    ...curves.flatMap((c) => c.curve.map(([, x, z]): [number, number] => [x, z])),
  ];
  const far = Math.max(1, ...places.map(([x]) => Math.abs(x) + 0.1));
  const high = Math.max(1.7, ...places.map(([, z]) => z + 0.1));
  const low = Math.min(0, ...places.map(([, z]) => z - 0.05));
  const scale = WIDTH / (2 * far);
  const X = (x: number) => WIDTH / 2 + x * scale;
  const Y = (z: number) => TOP + (high - z) * scale;
  const ground = Y(low);
  const height = ground + FLOOR;
  const heights = Array.from({ length: Math.floor(high / 0.5) }, (_, i) => (i + 1) * 0.5);
  const w = HALF_PLATE * scale;

  return (
    <>
      <svg viewBox={`0 0 ${WIDTH} ${height}`} className={styles.chart} role="group" aria-label={label}>
        {heights.map((z) => (
          <g key={z}>
            <line className={styles.grid} x1="26" x2={WIDTH} y1={Y(z)} y2={Y(z)} />
            <text x="0" y={Y(z) + 3}>
              {z.toFixed(1)}m
            </text>
          </g>
        ))}
        <g aria-hidden="true">
          <path
            className={styles.floor}
            d={`M${X(-0.42)} ${ground + 6}L${X(-0.62)} ${height}M${X(0.42)} ${ground + 6}L${X(0.62)} ${height}`}
          />
          <path
            className={styles.plate}
            d={`M${X(0)} ${ground + 12}l${w * 0.9} 14l${w * 0.15} 18h${-w * 2.1}l${w * 0.15} -18z`}
          />
        </g>
        {zone && (
          <g>
            {THIRDS.map((at) => (
              <g key={at} className={styles.inner}>
                <line
                  x1={X(-HALF_PLATE + at * 2 * HALF_PLATE)}
                  x2={X(-HALF_PLATE + at * 2 * HALF_PLATE)}
                  y1={Y(zone[1])}
                  y2={Y(zone[0])}
                />
                <line
                  x1={X(-HALF_PLATE)}
                  x2={X(HALF_PLATE)}
                  y1={Y(zone[0] + at * (zone[1] - zone[0]))}
                  y2={Y(zone[0] + at * (zone[1] - zone[0]))}
                />
              </g>
            ))}
            <rect
              className={styles.zone}
              x={X(-HALF_PLATE)}
              y={Y(zone[1])}
              width={2 * w}
              height={(zone[1] - zone[0]) * scale}
            />
          </g>
        )}
        {curves.map((c) => (
          <path
            key={c.key}
            className={selected && c.key !== selected ? styles.faint : styles.trail}
            d={ribbon(c.curve.map(([, x, z]) => [X(x), Y(z)]))}
          />
        ))}
        {links.map(([a, b]) => {
          const [from, to] = [points.find((p) => p.key === a), points.find((p) => p.key === b)];
          return (
            from &&
            to && (
              <line
                key={a}
                className={styles.link}
                x1={X(from.course[0])}
                y1={Y(from.course[1])}
                x2={X(to.course[0])}
                y2={Y(to.course[1])}
              />
            )
          );
        })}
        {points.map((p) => {
          const [x, z] = p.course;
          const mark = <MarkPath style={p.style} className={styles.ring} />;
          const at = `translate(${X(x).toFixed(1)} ${Y(z).toFixed(1)})`;
          if (!onPick)
            return (
              <g key={p.key} transform={`${at} scale(1.7)`} role="img" aria-label={p.label}>
                {mark}
              </g>
            );
          return (
            <g
              key={p.key}
              transform={at}
              className={p.key === selected ? `${styles.dot} ${styles.selected}` : styles.dot}
              role="button"
              aria-pressed={selected === undefined ? undefined : p.key === selected}
              tabIndex={0}
              aria-label={p.label}
              onClick={() => onPick(p.key)}
              onKeyDown={(e) => {
                if (e.key !== "Enter" && e.key !== " ") return;
                e.preventDefault();
                onPick(p.key);
              }}
              onPointerEnter={() => setActive(p.label)}
              onPointerLeave={() => setActive("")}
              onFocus={() => setActive(p.label)}
              onBlur={() => setActive("")}
            >
              <circle r="11" fill="transparent" />
              {mark}
              {p.tag && (
                <text x="9" y="-6" className={styles.tag}>
                  {p.tag}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <p className={styles.note}>{active || hint}</p>
    </>
  );
}
