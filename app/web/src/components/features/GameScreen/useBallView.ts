import { useMemo, useState } from "react";

import type { Dashboard } from "../../../../../shared/analysis";
import { courseText, linksOf, upToPlate } from "../../../lib/course";
import { METRIC_UNITS, metricDigits, styleOf, typeStyles, typicalZone } from "../../../lib/pitches";
import type { PoseLayer } from "../../ui/PoseStage";
import type { Ball } from "./list";

/** 選んだ球と、同じ打席の球の、コースと姿勢。球種と結果は、分析を作り直す前でも今の入力のものを使う。 */
export function useBallView(data: Dashboard | null, ball: Ball, mates: Ball[]) {
  const [trails, setTrails] = useState(false);
  const types = useMemo(() => typeStyles(data?.pitches ?? []), [data]);
  const own = (mates.length ? mates : [ball]).map((b) => ({
    ...b,
    style: styleOf(types, b.type),
    found: data?.pitches.find((p) => p.key === b.key) ?? null,
  }));
  const now = own.find((b) => b.key === ball.key);
  const found = now?.found ?? null;
  const skeleton = data?.skeletons[ball.key];

  // 映像が違うとカメラの位置も違うので、同じ映像の球だけを重ねる。選んだ球は最後に描き、隠れないようにする
  const layers: PoseLayer[] = own
    .flatMap((b) => {
      const frames = b.video === ball.video ? data?.skeletons[b.key]?.frames : undefined;
      return frames?.length ? [{ key: b.key, frames, color: b.style.color, faint: b.key !== ball.key }] : [];
    })
    .sort((a, b) => Number(b.faint) - Number(a.faint));

  return {
    trails,
    setTrails,
    found,
    layers,
    /** 映像の始まりからリリースまでの秒。骨格が無ければ null */
    clipSec: skeleton?.frames.length ? skeleton.clipSec : null,
    cap: skeleton?.cap ?? [],
    zone: typicalZone(own.flatMap((b) => b.found ?? [])),
    points: own.flatMap((b) =>
      b.found?.course
        ? [
            {
              key: b.key,
              course: b.found.course,
              style: b.style,
              label: `${b.place ? `${b.place}球目｜` : ""}${b.type || "球種未入力"}｜${b.outcome || "結果未入力"}`,
              tag: b.place ? String(b.place) : undefined,
            },
          ]
        : [],
    ),
    links: trails ? [] : linksOf(own.map((b) => ({ key: b.key, course: b.found?.course ?? null }))),
    curves: own
      .filter((b) => trails || b.key === ball.key)
      .flatMap((b) => {
        const curve = b.found && upToPlate(b.found.curve, b.found.course);
        return curve ? [{ key: b.key, curve }] : [];
      }),
    flights: own
      .filter((b) => trails || b.key === ball.key)
      .flatMap((b) => (b.found?.flight ? [{ key: b.key, color: b.style.color, flight: b.found.flight }] : [])),
    facts: found
      ? [
          { label: "コース", value: courseText(found), help: "" },
          { label: "打者", value: found.side || "左右は不明", help: "" },
          ...(data?.metrics ?? []).map((m) => {
            const value = found.form[m.key] ?? null;
            const text =
              value === null ? "測れていない" : `${value.toFixed(metricDigits(m.key))} ${METRIC_UNITS[m.key] ?? ""}`;
            return { label: m.label, value: text, help: m.help };
          }),
        ]
      : [],
  };
}
export type BallView = ReturnType<typeof useBallView>;
