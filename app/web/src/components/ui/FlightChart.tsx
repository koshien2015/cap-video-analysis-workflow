import type { Flight } from "../../../../shared/analysis";
import { placeAt } from "../../lib/course";
import styles from "./ZonePanel.module.css";

interface Props {
  /** 選んだ球は、ほかの球に隠れないように最後に描く */
  flights: { key: string; flight: Flight }[];
  selected: string;
  zone: [number, number] | null;
  /** リリースからの秒。その時刻の位置に印を出す */
  t?: number;
}

const WIDTH = 400;
/** 描く奥行きの範囲（m）。ベースの前の辺が 0 */
const [FROM, TO] = [-9.4, 0.6];
const SCALE = WIDTH / (TO - FROM);
const TICKS = [-8, -6, -4, -2, 0];
const LABEL = 16;
/** ホームベースの幅の半分と、奥行き（m） */
const [HALF_PLATE, PLATE_DEPTH] = [0.216, 0.432];

const X = (y: number) => (y - FROM) * SCALE;

function noteOf(flight: Flight | undefined): string {
  if (!flight) return "この球の軌道は、読めた位置が足りないので出せません";
  const how = flight.timed
    ? "捕球のコマから求めた、この球の速さによる推定"
    : `${flight.arrival.toFixed(2)}秒でベースに届くとみなした目安`;
  return `${how}。途中で徐々に減速するとみなす。縦横は同じ縮尺`;
}

/** 軌道を横と上から見た図。左が投手、右がベース。 */
export function FlightChart({ flights, selected, zone, t }: Props) {
  const own = flights.find((f) => f.key === selected)?.flight;
  const order = [...flights].sort((a, b) => Number(a.key === selected) - Number(b.key === selected));
  const places = flights.flatMap((f) => f.flight.path);
  const high = Math.max(1.8, ...places.map(([, , , z]) => z + 0.1));
  const far = Math.max(0.6, ...places.map(([, x]) => Math.abs(x) + 0.1));
  const now = own && t !== undefined ? placeAt(own.path, t) : null;

  const Z = (z: number) => LABEL + (high - z) * SCALE;
  // 投手の右手側は、上から見て左から右へ投げるときの手前（下）になる
  const S = (x: number) => LABEL + (far + x) * SCALE;
  const floor = Z(0);
  const depth = LABEL + 2 * far * SCALE;

  const lines = (across: (p: Flight["path"][number]) => number) =>
    order.map((f) => (
      <polyline
        key={f.key}
        className={f.key === selected ? styles.path : `${styles.path} ${styles.pathFaint}`}
        points={f.flight.path.map((p) => `${X(p[2]).toFixed(1)},${across(p).toFixed(1)}`).join(" ")}
      />
    ));

  return (
    <div role="group" aria-label="横と上から見た軌道（推定）" className={styles.flight}>
      <svg viewBox={`0 0 ${WIDTH} ${floor + LABEL}`} className={styles.chart} role="img" aria-label="横から見た軌道">
        <text x="0" y="10">
          横から
        </text>
        {TICKS.map((y) => (
          <g key={y}>
            <line className={styles.grid} x1={X(y)} x2={X(y)} y1={LABEL} y2={floor} />
            <text x={X(y)} y={floor + 12} textAnchor="middle">
              {y ? `${-y}m` : "ベース"}
            </text>
          </g>
        ))}
        <line className={styles.ground} x1="0" x2={WIDTH} y1={floor} y2={floor} />
        {zone && <line className={styles.zone} x1={X(0)} x2={X(0)} y1={Z(zone[1])} y2={Z(zone[0])} />}
        {lines((p) => Z(p[3]))}
        {now && <circle className={styles.now} cx={X(now[1])} cy={Z(now[2])} r="4" />}
      </svg>
      <svg viewBox={`0 0 ${WIDTH} ${depth}`} className={styles.chart} role="img" aria-label="上から見た軌道">
        <text x="0" y="10">
          上から（下が、投手から見て右）
        </text>
        {TICKS.map((y) => (
          <line key={y} className={styles.grid} x1={X(y)} x2={X(y)} y1={LABEL} y2={depth} />
        ))}
        <line className={styles.grid} x1="0" x2={WIDTH} y1={S(0)} y2={S(0)} />
        <path
          className={styles.plate}
          d={`M${X(0)} ${S(-HALF_PLATE)}H${X(PLATE_DEPTH / 2)}L${X(PLATE_DEPTH)} ${S(0)}L${X(PLATE_DEPTH / 2)} ${S(HALF_PLATE)}H${X(0)}z`}
        />
        {lines((p) => S(p[1]))}
        {now && <circle className={styles.now} cx={X(now[1])} cy={S(now[0])} r="4" />}
      </svg>
      <p className={styles.note}>{noteOf(own)}</p>
    </div>
  );
}
