import { useMemo, useState } from "react";

import type { AtBat, Dashboard, Pitch } from "../../../../../shared/analysis";
import { batterLabel, groupByType, HALVES, mainPitcher, pitcherLabel, styleOf, typeStyles } from "../../../lib/pitches";
import { Stats } from "../../../lib/stats";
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

const pitchesSeen = (p: Pitch, filter: { pitcher: string; video: string }) =>
  (!filter.pitcher || p.pitcher === filter.pitcher) && (!filter.video || p.game === filter.video);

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

/** gameId は映像。それが入る試合の、全部の映像をまとめる。 */
export function useGameSummary(data: Dashboard, gameId: string) {
  const match = data.games.find((g) => g.id === gameId)?.match ?? gameId;
  const videos = useMemo(
    () => data.games.filter((g) => g.match === match).sort((a, b) => a.number - b.number),
    [data, match],
  );
  const all = useMemo(() => videos.flatMap((v) => data.pitches.filter((p) => p.game === v.id)), [data, videos]);
  const types = useMemo(() => typeStyles(data.pitches), [data]);
  const [filter, setFilter] = useState(() => ({ video: "", pitcher: mainPitcher(data, all), type: "", side: "" }));

  const pitches = useMemo(
    () => Stats.filterPitches(all, filter).filter((p) => !filter.video || p.game === filter.video),
    [all, filter],
  );
  const pitchers = data.pitchers
    .filter((p) => all.some((q) => q.pitcher === p.id))
    .map((p) => ({ value: p.id, label: pitcherLabel(p, data.pitchers) }));

  // カメラの位置は映像ごとに違うので、姿勢は1本の映像の中だけでまとめる
  const posed = videos.find((v) => v.id === (filter.video || gameId)) ?? videos[0];

  const atBats = data.atBats
    .map((a) =>
      atBatRow(
        a,
        all.filter((p) => p.atBat === a.key),
      ),
    )
    .filter((a) => a.pitches.some((p) => pitchesSeen(p, filter)));

  // 絞り込みの無い球種は、試合ごとの中央値をそのまま重ねる。左右の絞り込みは姿勢に効かない
  const poses = useMemo(() => {
    const order = [...types.keys()];
    return data.poses
      .filter(
        (p) =>
          p.game === posed?.id && p.pitcher === filter.pitcher && (!filter.type || Stats.typeOf(p) === filter.type),
      )
      .map((p) => ({ style: styleOf(types, p.type), count: p.count, frames: p.frames }))
      .sort((a, b) => order.indexOf(a.style.label) - order.indexOf(b.style.label));
  }, [data, posed, filter.pitcher, filter.type, types]);
  const layers: PoseLayer[] = useMemo(
    () => poses.map((p) => ({ key: p.style.label, frames: p.frames, color: p.style.color })),
    [poses],
  );

  return {
    match,
    all,
    pitches,
    videoOptions: videos.length > 1 ? videos.map((v) => ({ value: v.id, label: `映像${v.number} ${v.id}` })) : [],
    /** 姿勢をまとめた映像。1本だけの試合では言わなくてよい */
    posed: videos.length > 1 && posed ? `映像${posed.number}` : "",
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
  };
}

export type GameModel = ReturnType<typeof useGameSummary>;
