import { useMemo, useState } from "react";

import type { Dashboard, Pitcher, Relation } from "../../../../../shared/analysis";
import {
  groupByType,
  mainPitcher,
  METRIC_UNITS,
  metricDigits,
  pitcherLabel,
  signed,
  typeStyles,
} from "../../../lib/pitches";
import { Stats } from "../../../lib/stats";

const TEAMS = { own: "自チーム", opponent: "相手", "": "未設定" };
const VERDICTS = { related: "● 関係がありそう", unclear: "○ はっきりしない", few: "– 球数が足りない" };
const ORDER: Relation["verdict"][] = ["related", "unclear", "few"];
const TINY = 0.001;

function relationRows(data: Dashboard, pitcher: Pitcher) {
  return [...pitcher.relations]
    .sort((a, b) => ORDER.indexOf(a.verdict) - ORDER.indexOf(b.verdict) || Math.abs(b.r ?? 0) - Math.abs(a.r ?? 0))
    .map((r) => {
      const metric = data.metrics.find((m) => m.key === r.metric);
      const enough = r.verdict !== "few" && r.r !== null && r.p !== null;
      return {
        key: r.metric,
        label: metric?.label ?? r.metric,
        help: metric?.help ?? "",
        verdict: VERDICTS[r.verdict],
        base: `${r.count}球のうちボール${r.balls}球`,
        thirds: r.count ? r.thirds : [],
        r: enough ? signed(r.r ?? 0) : "",
        chance: enough ? `偶然の確率 ${(r.p ?? 1) < TINY ? "0.1%未満" : `${((r.p ?? 1) * 100).toFixed(1)}%`}` : "",
        games: enough ? Object.entries(r.games).map(([game, [v, n]]) => `${game} ${signed(v)}（${n}球）`) : [],
      };
    });
}

function steadyRows(data: Dashboard, pitcher: Pitcher) {
  return pitcher.steadiness.map((s) => ({
    label: `${s.type || Stats.UNTYPED} ${s.count}球`,
    values: data.metrics.map((m) => {
      const v = s.spread[m.key] ?? null;
      return v === null ? "–" : `±${v.toFixed(metricDigits(m.key))}`;
    }),
  }));
}

export function useTrends(data: Dashboard) {
  const types = useMemo(() => typeStyles(data.pitches), [data]);
  const [filter, setFilter] = useState(() => ({
    pitcher: mainPitcher(data, data.pitches),
    game: "",
    type: "",
    side: "",
  }));
  const pitches = Stats.filterPitches(data.pitches, filter);
  const everyone = Stats.filterPitches(data.pitches, { ...filter, pitcher: "" });
  const mine = Stats.filterPitches(data.pitches, { pitcher: filter.pitcher });
  const pitcher = data.pitchers.find((p) => p.id === filter.pitcher);
  const named = (p: Pitcher) => pitcherLabel(p, data.pitchers);

  return {
    types,
    pitches,
    filter,
    setFilter: (patch: Partial<typeof filter>) => setFilter((old) => ({ ...old, ...patch })),
    /** 投手を変えると、その投手に無い試合や球種の絞り込みが残らないように外す */
    choosePitcher: (id: string) => setFilter({ pitcher: id, game: "", type: "", side: "" }),
    pitcherOptions: data.pitchers.map((p) => ({ value: p.id, label: named(p) })),
    gameOptions: data.games.filter((g) => mine.some((p) => p.game === g.id)).map((g) => ({ value: g.id, label: g.id })),
    typeOptions: groupByType(mine, types).map((g) => ({ value: g.style.label, label: g.style.label })),
    sideOptions: ["左打者", "右打者"]
      .filter((s) => mine.some((p) => p.side === s))
      .map((s) => ({ value: s, label: s })),
    compare: data.pitchers
      .map((p) => ({
        id: p.id,
        name: named(p),
        team: TEAMS[p.team],
        pitches: everyone.filter((q) => q.pitcher === p.id),
      }))
      .filter((row) => row.pitches.length > 0),
    name: pitcher ? named(pitcher) : "",
    relations: pitcher ? relationRows(data, pitcher) : [],
    steadiness: pitcher ? steadyRows(data, pitcher) : [],
    steadyHeads: data.metrics.map((m) => ({
      key: m.key,
      label: `${m.label}（${METRIC_UNITS[m.key] ?? ""}）`,
      help: m.help,
    })),
    untyped: mine.filter((p) => !p.type && p.ball !== null).length,
  };
}

export type TrendsModel = ReturnType<typeof useTrends>;
