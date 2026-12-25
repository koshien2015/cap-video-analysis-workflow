import { useEffect, useRef, useState, type PointerEvent } from "react";

import type { GameVideo, Point, Values } from "../../../../../shared/setup";
import { frameSrc } from "../../../lib/api";
import { grab, isSet, ordered, pointAt, rectOf, SHAPES, withNumber, type ShapeKey } from "./shapes";

/** スライダーを動かしている間は画像を取りに行かない */
const SETTLE_MS = 250;

export function usePositions(
  gameId: string,
  video: GameVideo,
  values: Values,
  onChange: (patch: Partial<Values>) => void,
) {
  const [key, setKey] = useState<ShapeKey>(() => (SHAPES.find((s) => !isSet(values, s)) ?? SHAPES[0]).key);
  const [sec, setSec] = useState(() => Math.round(video.durationSec * 0.3));
  const [shown, setShown] = useState(sec);
  const [image, setImage] = useState<"loading" | "ready" | "failed">("loading");
  /** 拡大して見せる所 */
  const [focus, setFocus] = useState<Point | null>(null);
  /** ドラッグの始まり。両端なら、動かしている端 */
  const drag = useRef<{ from: Point; end: number } | null>(null);
  const shape = SHAPES.find((s) => s.key === key) ?? SHAPES[0];
  const size: [number, number] = [video.width, video.height];

  useEffect(() => {
    if (sec === shown) return;
    const timer = setTimeout(() => {
      setShown(sec);
      setImage("loading");
    }, SETTLE_MS);
    return () => clearTimeout(timer);
  }, [sec, shown]);

  const at = (e: PointerEvent<SVGSVGElement>): Point => {
    const box = e.currentTarget.getBoundingClientRect();
    return pointAt((e.clientX - box.left) / box.width, (e.clientY - box.top) / box.height);
  };

  return {
    shape,
    size,
    sec,
    src: frameSrc(gameId, shown),
    image,
    focus,
    setImage,
    choose: (next: ShapeKey) => {
      setKey(next);
      setFocus(null);
    },
    seek: (to: number) => setSec(Math.min(Math.floor(video.durationSec), Math.max(0, Math.round(to)))),
    clear: () => onChange({ [shape.key]: shape.kind === "rect" ? null : [] }),
    setNumber: (field: number, n: number) => {
      const next = withNumber(values, shape, size, field, n);
      if (next === values) return;
      onChange({ [shape.key]: next[shape.key] });
      if (shape.kind === "ends") setFocus(next[shape.key][Math.floor(field / 2)] ?? null);
    },
    down: (e: PointerEvent<SVGSVGElement>) => {
      if (e.button !== 0) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      const from = at(e);
      if (shape.kind === "ends") {
        const { index, ends } = grab(values[shape.key], from, video.width / video.height);
        drag.current = { from, end: index };
        onChange({ [shape.key]: ends });
      } else drag.current = { from, end: 0 };
      setFocus(from);
    },
    move: (e: PointerEvent<SVGSVGElement>) => {
      const now = at(e);
      setFocus(now);
      if (!drag.current) return;
      if (shape.kind === "ends") {
        onChange({ [shape.key]: values[shape.key].with(drag.current.end, now) });
      } else {
        const rect = rectOf(drag.current.from, now);
        if (rect) onChange({ [shape.key]: rect });
      }
    },
    up: () => {
      if (drag.current && shape.kind === "ends") onChange({ [shape.key]: ordered(values[shape.key]) });
      drag.current = null;
    },
  };
}
