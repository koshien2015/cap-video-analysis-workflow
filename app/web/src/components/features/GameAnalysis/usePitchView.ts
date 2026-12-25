import { useMemo, useState, type RefObject } from "react";

import type { Dashboard, Pitch } from "../../../../../shared/analysis";
import { videoSrc } from "../../../lib/api";
import { batterLabel, pitcherLabel, pitchTitle, signed, styleOf } from "../../../lib/pitches";
import type { PoseLayer } from "../../ui/PoseStage";
import { usePlayer } from "../../ui/usePlayer";
import type { Types } from "./useGameAnalysis";

export function courseText(p: Pitch): string {
  if (!p.course) return p.bounced ? "ベースの前で床に着いた" : "未読";
  const zone = p.inZone === null ? "ゾーンは不明" : p.inZone ? "ゾーン内" : "ゾーン外";
  const extended = p.extended ? "。読めた位置から少し延ばした値" : "";
  return `左右 ${signed(p.course[0])}m、高さ ${p.course[1].toFixed(2)}m（${zone}）${extended}`;
}

/** 軌道は、コースとして測った所（ベースの上）で止める。その先は捕手側へ抜けた分なので描かない。 */
export function upToPlate(curve: Pitch["curve"], course: Pitch["course"]): Pitch["curve"] {
  if (!curve || !course) return curve;
  const gaps = curve.map(([, x, z]) => Math.hypot(x - course[0], z - course[1]));
  return curve.slice(0, gaps.indexOf(Math.min(...gaps)) + 1);
}

export function curveOf(pitch: Pitch) {
  const curve = upToPlate(pitch.curve, pitch.course);
  return curve ? [{ key: pitch.key, curve }] : [];
}

export function usePitchView(data: Dashboard, pitch: Pitch, types: Types, video: RefObject<HTMLVideoElement | null>) {
  const [hasVideo, setHasVideo] = useState(true);
  const found = data.skeletons[pitch.key];
  const skeleton = found?.frames.length ? found : null;
  const style = styleOf(types, pitch.type);
  const from = skeleton?.frames[0]?.[0] ?? 0;
  const to = skeleton?.frames.at(-1)?.[0] ?? 0;
  const player = usePlayer({ from, to, video, clipSec: skeleton?.clipSec ?? 0 });
  const layers: PoseLayer[] = useMemo(
    () => (skeleton ? [{ key: pitch.key, frames: skeleton.frames, color: "var(--c1)" }] : []),
    [skeleton, pitch.key],
  );

  const pitcher = data.pitchers.find((p) => p.id === pitch.pitcher);
  const atBat = data.atBats.find((a) => a.key === pitch.atBat);
  const course = courseText(pitch);
  const place = pitch.atBatPitch ? `${pitch.atBatPitch}球目` : "何球目かは不明";

  return {
    style,
    skeleton,
    layers,
    player,
    from,
    to,
    hasVideo,
    dropVideo: () => setHasVideo(false),
    videoSrc: videoSrc(pitch.game, pitch.id),
    course,
    curves: curveOf(pitch),
    points: pitch.course ? [{ key: pitch.key, course: pitch.course, style, label: pitchTitle(pitch) }] : [],
    hint: pitch.course || pitch.curve ? "投手側から見た推定。曲がりや落ちの大きさは測れない" : `コース: ${course}`,
    headline: [
      { label: "結果", value: pitch.outcome || "未入力" },
      { label: "球速", value: pitch.speed === null ? "未入力" : `${pitch.speed} km/h` },
      { label: "カウント（B-S）", value: pitch.count ? pitch.count.join("-") : "不明" },
      { label: "打者", value: atBat ? batterLabel(atBat) : "不明" },
      { label: "投手", value: pitcher ? pitcherLabel(pitcher, data.pitchers) : "不明" },
    ],
    facts: [
      { label: "コース", value: course },
      { label: "打者", value: pitch.side || "左右は不明" },
      ...(atBat ? [{ label: "打席", value: `${place}。結果は${atBat.result || "なし"}（${atBat.status}）` }] : []),
      { label: "区間", value: pitch.id },
    ],
  };
}
