import type { TypeGroup } from "../../lib/pitches";
import { Mark } from "./Mark";
import styles from "./ZonePanel.module.css";

const RADIUS = 34;
const LENGTH = 2 * Math.PI * RADIUS;
const GAP = 2;

/** 投球数と球種の内訳。数は隣の凡例に出す。 */
export function TypeDonut({ groups }: { groups: TypeGroup[] }) {
  const total = groups.reduce((n, g) => n + g.pitches.length, 0);
  const starts = groups.map((_, i) => groups.slice(0, i).reduce((n, g) => n + g.pitches.length, 0));
  const gap = groups.length > 1 ? GAP : 0;
  return (
    <div className={styles.donut}>
      <svg viewBox="0 0 90 90" width="96" height="96" aria-hidden="true">
        {groups.map((g, i) => (
          <circle
            key={g.style.label}
            cx="45"
            cy="45"
            r={RADIUS}
            fill="none"
            stroke={g.style.color}
            strokeWidth="9"
            strokeDasharray={`${Math.max(1, (g.pitches.length / total) * LENGTH - gap)} ${LENGTH}`}
            transform={`rotate(${((starts[i] ?? 0) / total) * 360 - 90} 45 45)`}
          />
        ))}
        <text x="45" y="50" textAnchor="middle" className={styles.total}>
          {total}
        </text>
        <text x="45" y="62" textAnchor="middle" className={styles.unit}>
          球
        </text>
      </svg>
      <ul className={styles.legend}>
        {groups.map((g) => (
          <li key={g.style.label}>
            <Mark style={g.style} /> {g.style.label} {g.pitches.length}球
          </li>
        ))}
      </ul>
    </div>
  );
}
