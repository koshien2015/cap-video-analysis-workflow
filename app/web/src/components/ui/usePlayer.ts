import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

/** 見比べるために、ふだんの半分の速さで動かす */
const SPEED = 0.5;
const RELEASE = 0;

interface Options {
  /** 動かす範囲（リリースからの秒） */
  from: number;
  to: number;
  /** 一緒に動かす動画と、その始まりからリリースまでの秒 */
  video?: RefObject<HTMLVideoElement | null>;
  clipSec?: number;
}

/** 骨格の時刻。動画があれば動画の時刻に合わせ、ずれを溜めない。 */
export function usePlayer({ from, to, video, clipSec = 0 }: Options) {
  const [t, setT] = useState(RELEASE);
  const [playing, setPlaying] = useState(false);
  const now = useRef(RELEASE);

  const move = useCallback((next: number) => {
    now.current = next;
    setT(next);
  }, []);

  /** 動画を今の時刻に合わせる。読み込み終わったときにも呼ぶ */
  const align = useCallback(() => {
    const film = video?.current;
    if (film && film.readyState > 0) film.currentTime = Math.max(0, now.current + clipSec);
  }, [video, clipSec]);

  const seek = (next: number) => {
    setPlaying(false);
    move(next);
    align();
  };

  const toggle = () => {
    if (!playing && (now.current >= to || now.current === RELEASE)) {
      move(from);
      align();
    }
    setPlaying(!playing);
  };

  useEffect(() => {
    if (!playing) return;
    const film = video?.current;
    const synced = film && film.readyState > 0 ? film : null;
    if (synced) {
      synced.playbackRate = SPEED;
      synced.play().catch(() => setPlaying(false));
    }
    let last = performance.now();
    let id = requestAnimationFrame(function tick(time) {
      const next = synced ? synced.currentTime - clipSec : now.current + ((time - last) / 1000) * SPEED;
      last = time;
      move(Math.min(to, Math.max(from, next)));
      if (next >= to || synced?.ended) return setPlaying(false);
      id = requestAnimationFrame(tick);
    });
    return () => {
      cancelAnimationFrame(id);
      synced?.pause();
    };
  }, [playing, from, to, video, clipSec, move]);

  return { t, playing, seek, toggle, align };
}

export type Player = ReturnType<typeof usePlayer>;
