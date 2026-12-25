import { useMemo, useState } from "react";

import type { Dashboard, Pitch } from "../../../../../shared/analysis";
import { courseNote, pitchTitle, styleOf, typicalZone } from "../../../lib/pitches";
import type { PoseLayer } from "../../ui/PoseStage";
import type { AtBatRow, Types } from "./useGameAnalysis";
import { courseText, curveOf } from "./usePitchView";

const STATUS: Record<string, string> = {
  一致: "スコアブックと一致",
  確認済み: "人が区切りを確かめた打席",
  仮: "カウントだけで仮に区切った打席",
};

/** 投げた順に結ぶ組。間にコースの分からない球があれば、続けて投げたように見えるので結ばない。 */
export function linksOf(pitches: Pitch[]): [string, string][] {
  return pitches.flatMap((p, i): [string, string][] => {
    const next = pitches[i + 1];
    return p.course && next?.course ? [[p.key, next.key]] : [];
  });
}

export function useAtBatView(data: Dashboard, atBat: AtBatRow, types: Types) {
  const { pitches } = atBat;
  const [selected, select] = useState(pitches[0]?.key ?? "");
  const [trails, setTrails] = useState(false);

  // 選んだ球を最後に描き、ほかの球の下に隠れないようにする
  const layers: PoseLayer[] = useMemo(
    () =>
      pitches
        .flatMap((p) => {
          const frames = data.skeletons[p.key]?.frames;
          return frames?.length
            ? [{ key: p.key, frames, color: styleOf(types, p.type).color, faint: p.key !== selected }]
            : [];
        })
        .sort((a, b) => Number(b.faint) - Number(a.faint)),
    [data, pitches, types, selected],
  );

  return {
    selected,
    select,
    trails,
    setTrails,
    layers,
    hasPose: layers.some((l) => l.key === selected),
    about: [atBat.about, `${pitches.length}球`, STATUS[atBat.status]].filter(Boolean).join("、"),
    zone: typicalZone(pitches),
    links: trails ? [] : linksOf(pitches),
    curves: pitches.filter((p) => trails || p.key === selected).flatMap(curveOf),
    note: courseNote(pitches),
    points: pitches.flatMap((p, i) =>
      p.course
        ? [
            {
              key: p.key,
              course: p.course,
              style: styleOf(types, p.type),
              label: `${i + 1}球目｜${pitchTitle(p)}`,
              tag: String(i + 1),
            },
          ]
        : [],
    ),
    hasSpeed: pitches.some((p) => p.speed !== null),
    rows: pitches.map((p, i) => ({
      key: p.key,
      id: p.id,
      game: p.game,
      number: i + 1,
      count: p.count ? p.count.join("-") : "不明",
      style: styleOf(types, p.type),
      outcome: p.outcome || "未入力",
      speed: p.speed === null ? "未入力" : `${p.speed} km/h`,
      course: courseText(p),
    })),
  };
}
