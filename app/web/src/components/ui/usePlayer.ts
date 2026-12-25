import { useCallback, useEffect, useRef, useState } from "react";

/** 見比べるために、ふだんの半分の速さで動かす */
const SPEED = 0.5;
const RELEASE = 0;

interface Options {
  /** 動かす範囲（リリースからの秒） */
  from: number;
  to: number;
}

/** 何球もまとめた骨格の時刻。1球の姿勢は、映像の時刻に合わせるので使わない。 */
export function usePlayer({ from, to }: Options) {
  const [t, setT] = useState(RELEASE);
  const [playing, setPlaying] = useState(false);
  const now = useRef(RELEASE);

  const move = useCallback((next: number) => {
    now.current = next;
    setT(next);
  }, []);

  const seek = (next: number) => {
    setPlaying(false);
    move(next);
  };

  const toggle = () => {
    if (!playing && (now.current >= to || now.current === RELEASE)) move(from);
    setPlaying(!playing);
  };

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let id = requestAnimationFrame(function tick(time) {
      const next = now.current + ((time - last) / 1000) * SPEED;
      last = time;
      move(Math.min(to, Math.max(from, next)));
      if (next >= to) return setPlaying(false);
      id = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(id);
  }, [playing, from, to, move]);

  return { t, playing, seek, toggle };
}

export type Player = ReturnType<typeof usePlayer>;
