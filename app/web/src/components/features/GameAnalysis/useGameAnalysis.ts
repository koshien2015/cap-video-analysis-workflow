import { useMemo, useState } from "react";

import type { AtBat, Dashboard, Pitch } from "../../../../../shared/analysis";
import {
  batterLabel,
  groupByType,
  mainPitcher,
  pitcherLabel,
  styleOf,
  typeStyles,
  type MarkStyle,
} from "../../../lib/pitches";
import { Stats } from "../../../lib/stats";
import { atBatHref, gameHref } from "../../../useRoute";
import type { PoseLayer } from "../../ui/PoseStage";

export interface AtBatRow {
  key: string;
  seq: number;
  title: string;
  about: string;
  result: string;
  status: string;
  warning: string;
  pitches: Pitch[];
}

const HALVES = { top: "表", bottom: "裏" };
const COUNTS: { label: string; has: (count: [number, number]) => boolean }[] = [
  { label: "初球", has: ([b, s]) => b === 0 && s === 0 },
  { label: "2球目から、2ストライクになる前", has: ([b, s]) => b + s > 0 && s < 2 },
  { label: "2ストライク", has: ([, s]) => s === 2 },
];

/** カウントごとの球種の数。決められない球は「不明」に残し、合計が球数と合うようにする。 */
export function countRows(pitches: Pitch[]) {
  const rows = COUNTS.map((c) => ({ label: c.label, pitches: pitches.filter((p) => p.count && c.has(p.count)) }));
  return [...rows, { label: "カウント不明", pitches: pitches.filter((p) => !p.count) }].filter((r) => r.pitches.length);
}

export function atBatRow(atBat: AtBat, pitches: Pitch[]): AtBatRow {
  const inning = atBat.inning ? `${atBat.inning}回${atBat.half ? HALVES[atBat.half] : ""}` : "";
  return {
    key: atBat.key,
    seq: atBat.seq,
    title: batterLabel(atBat),
    about: [inning, atBat.side].filter(Boolean).join(" "),
    result: atBat.result || "結果なし",
    status: atBat.status,
    warning: atBat.status === "要確認" ? `要確認: ${atBat.note}` : "",
    pitches,
  };
}

export function useGameAnalysis(data: Dashboard, gameId: string, pitchId: string | null, atBatSeq: number | null) {
  const all = useMemo(() => data.pitches.filter((p) => p.game === gameId), [data, gameId]);
  const types = useMemo(() => typeStyles(data.pitches), [data]);
  const [filter, setFilter] = useState(() => ({ pitcher: mainPitcher(data, all), type: "", side: "" }));

  const pitches = useMemo(() => Stats.filterPitches(all, filter), [all, filter]);
  const pitchers = data.pitchers
    .filter((p) => all.some((q) => q.pitcher === p.id))
    .map((p) => ({ value: p.id, label: pitcherLabel(p, data.pitchers) }));

  const everyAtBat = data.atBats
    .filter((a) => a.game === gameId)
    .map((a) =>
      atBatRow(
        a,
        all.filter((p) => p.atBat === a.key),
      ),
    )
    .filter((a) => a.pitches.length > 0);
  const atBats = everyAtBat.filter((a) => !filter.pitcher || a.pitches.some((p) => p.pitcher === filter.pitcher));

  // 絞り込みの無い球種は、試合ごとの中央値をそのまま重ねる。左右の絞り込みは姿勢に効かない
  const poses = useMemo(() => {
    const order = [...types.keys()];
    return data.poses
      .filter(
        (p) => p.game === gameId && p.pitcher === filter.pitcher && (!filter.type || Stats.typeOf(p) === filter.type),
      )
      .map((p) => ({ style: styleOf(types, p.type), count: p.count, frames: p.frames }))
      .sort((a, b) => order.indexOf(a.style.label) - order.indexOf(b.style.label));
  }, [data, gameId, filter.pitcher, filter.type, types]);
  const layers: PoseLayer[] = useMemo(
    () => poses.map((p) => ({ key: p.style.label, frames: p.frames, color: p.style.color })),
    [poses],
  );

  const pitch = pitchId ? (all.find((p) => p.id === pitchId) ?? null) : null;
  // 絞り込みから外れた球を直接開いたときは、試合の全部の球の中で前後へ進む
  const order = pitch && !pitches.includes(pitch) ? all : pitches;
  const at = pitch ? order.indexOf(pitch) : -1;
  const atBat = everyAtBat.find((a) => (pitch ? a.key === pitch.atBat : a.seq === atBatSeq)) ?? null;
  const atBatOrder = atBat && !atBats.includes(atBat) ? everyAtBat : atBats;
  const atBatAt = atBat ? atBatOrder.indexOf(atBat) : -1;
  const steps = pitch
    ? { unit: "球", at, hrefs: order.map((p) => gameHref(gameId, p.id)) }
    : { unit: "打席", at: atBatAt, hrefs: atBatOrder.map((a) => atBatHref(gameId, a.seq)) };

  return {
    all,
    pitches,
    types,
    filter,
    setFilter: (patch: Partial<typeof filter>) => setFilter((old) => ({ ...old, ...patch })),
    pitchers,
    typeOptions: groupByType(all, types).map((g) => ({ value: g.style.label, label: g.style.label })),
    sideOptions: ["左打者", "右打者"].filter((s) => all.some((p) => p.side === s)).map((s) => ({ value: s, label: s })),
    atBats,
    counts: countRows(pitches),
    poses,
    layers,
    pitch,
    atBat,
    steps: {
      unit: steps.unit,
      previous: steps.at > 0 ? steps.hrefs[steps.at - 1] : undefined,
      next: steps.at >= 0 ? steps.hrefs[steps.at + 1] : undefined,
      place: `${steps.at + 1} / ${steps.hrefs.length}`,
    },
    /** 投球練習を除いて、この試合の何球目か */
    number: pitch ? all.indexOf(pitch) + 1 : 0,
  };
}

export type GameModel = ReturnType<typeof useGameAnalysis>;
export type Types = Map<string, MarkStyle>;
