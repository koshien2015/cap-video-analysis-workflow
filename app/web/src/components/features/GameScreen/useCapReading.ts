import { useEffect, useState } from "react";

import type { CapPitch, CapPoint } from "../../../../../shared/caps";
import { capFrameSrc } from "../../../lib/api";
import type { Ball } from "./list";
import { bounceOf, erase, lackOf, place, startOf, toggleBounce } from "./points";
import type { CapsModel } from "./useCaps";

/** 最初に見せるコマ。ベースに届くまでに4コマほど押せる所 */
const openingOf = (pitch: CapPitch) =>
  pitch.frames.find((f) => f >= (pitch.arrival ?? 0) - 6) ?? pitch.frames[0] ?? null;

/** 1球の読み取り。球を変えるときは key で作り直す。 */
export function useCapReading(caps: CapsModel, pitch: CapPitch, extend: number, ball: Ball) {
  const [chosen, setChosen] = useState<number | null>(null);
  const { frames } = pitch;
  const read = caps.readOf(ball.key);
  const points = startOf(read, pitch);
  const frame = chosen !== null && frames.includes(chosen) ? chosen : openingOf(pitch);

  useEffect(() => {
    // コマを送ったときに待たせないよう、この球の画像を先に読んでおく
    for (const f of frames) new Image().src = capFrameSrc(ball.video, ball.id, f);
  }, [frames, ball.video, ball.id]);

  const edit = (how: (old: CapPoint[]) => CapPoint[]) => {
    if (!caps.failure) caps.change(ball.key, (old) => how(startOf(old, pitch)));
  };
  const step = (by: number) => {
    const next = frames[frames.indexOf(frame ?? -1) + by];
    if (next !== undefined) setChosen(next);
  };
  return {
    points,
    frame,
    src: frame === null ? null : capFrameSrc(ball.video, ball.id, frame),
    point: points.find((p) => p.frame === frame) ?? null,
    bounce: bounceOf(points),
    lack: lackOf(points, pitch.arrival, extend),
    fromModel: read.length === 0 && points.length > 0,
    isRead: read.length > 0,
    show: setChosen,
    step,
    put: (x: number, y: number) => {
      if (frame === null || caps.failure) return;
      edit((old) => place(old, frame, x, y));
      step(1);
    },
    erase: () => frame !== null && edit((old) => erase(old, frame)),
    toggleBounce: () => frame !== null && edit((old) => toggleBounce(old, frame)),
    forget: () => edit(() => []),
  };
}

export type CapReading = ReturnType<typeof useCapReading>;
