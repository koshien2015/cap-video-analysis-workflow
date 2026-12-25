import { useState } from "react";

import type { Pitch } from "../../../../shared/analysis";
import {
  courseNote,
  GROUP_STYLES,
  groupByType,
  pitchTitle,
  styleOf,
  typicalZone,
  type MarkStyle,
} from "../../lib/pitches";
import { Mark } from "./Mark";
import { TypeDonut } from "./TypeDonut";
import { ZoneChart } from "./ZoneChart";
import styles from "./ZonePanel.module.css";

interface Props {
  pitches: Pitch[];
  types: Map<string, MarkStyle>;
  onPick: (pitch: Pitch) => void;
}

/** 何球もまとめたゾーンの図。1試合と、全試合の傾向で使う。 */
export function ZoneOverview({ pitches, types, onPick }: Props) {
  const [byResult, setByResult] = useState(false);
  const points = pitches.flatMap((p) =>
    p.course
      ? [
          {
            key: p.key,
            course: p.course,
            style: byResult ? GROUP_STYLES[p.group] : styleOf(types, p.type),
            label: `${p.id.slice(6)}｜${pitchTitle(p)}`,
          },
        ]
      : [],
  );
  const pick = (key: string) => {
    const found = pitches.find((p) => p.key === key);
    if (found) onPick(found);
  };
  return (
    <section className={styles.panel} aria-label="コース">
      <div className={styles.head}>
        <TypeDonut groups={groupByType(pitches, types)} />
        <div className={styles.switch} role="group" aria-label="点の色と形">
          <button type="button" aria-pressed={!byResult} onClick={() => setByResult(false)}>
            球種
          </button>
          <button type="button" aria-pressed={byResult} onClick={() => setByResult(true)}>
            結果
          </button>
        </div>
      </div>
      {byResult && (
        <ul className={styles.legend}>
          {Object.values(GROUP_STYLES).map((style) => (
            <li key={style.label}>
              <Mark style={style} /> {style.label}
            </li>
          ))}
        </ul>
      )}
      <ZoneChart
        points={points}
        zone={typicalZone(pitches)}
        label="投手側から見たコース（推定）"
        hint="投手側から見た推定の位置。点を押すと、その球を詳しく見る"
        onPick={pick}
      />
      <p className={styles.note}>{courseNote(pitches)}</p>
    </section>
  );
}
