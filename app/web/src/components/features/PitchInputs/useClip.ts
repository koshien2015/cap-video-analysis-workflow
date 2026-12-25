import { useState, type RefObject } from "react";

import type { SheetPitch } from "../../../../../shared/inputs";

/** リリースの少し前から見せる */
const LEAD_SEC = 0.7;

/** 動画の時刻と、元の動画のコマの番号を行き来する。切り出した動画の k 番目は、startFrame + k のコマ。 */
export function frameAt(sec: number, fps: number, { startFrame, endFrame }: SheetPitch): number {
  return Math.min(endFrame - 1, startFrame + Math.floor(sec * fps + 0.01));
}
/** そのコマの表示時間の真ん中。端を指すと、隣のコマが出ることがある */
export const timeOf = (frame: number, fps: number, { startFrame }: SheetPitch) => (frame - startFrame + 0.5) / fps;

function seek(film: HTMLVideoElement, sec: number, rate = film.playbackRate) {
  film.currentTime = sec;
  film.playbackRate = rate;
}

export function useClip(
  video: RefObject<HTMLVideoElement | null>,
  pitch: SheetPitch,
  fps: number,
  release: number | null,
) {
  const [frame, setFrame] = useState(pitch.startFrame);
  const [speed, setSpeed] = useState(0.5);
  const [zoomed, setZoomed] = useState(true);
  const [missing, setMissing] = useState(false);

  const read = () => {
    const now = frameAt(video.current?.currentTime ?? 0, fps, pitch);
    setFrame(now);
    return now;
  };
  const show = (next: number) => {
    const film = video.current;
    if (!film) return;
    film.pause();
    seek(film, timeOf(Math.min(pitch.endFrame - 1, Math.max(pitch.startFrame, next)), fps, pitch));
  };
  const replay = (rate = speed) => {
    const film = video.current;
    if (!film) return;
    seek(film, release === null ? 0 : Math.max(0, (release - pitch.startFrame) / fps - LEAD_SEC), rate);
    // 次の球へ移ると再生は途中で断られる。止まるだけなので知らせない
    film.play().catch(() => undefined);
  };

  return {
    frame,
    speed,
    zoomed,
    missing,
    read,
    replay: () => replay(),
    step: (by: number) => show(read() + by),
    showRelease: () => release !== null && show(release),
    setSpeed: (rate: number) => {
      setSpeed(rate);
      replay(rate);
    },
    toggleZoom: () => setZoomed((on) => !on),
    lose: () => setMissing(true),
    load: () => {
      setMissing(false);
      replay();
    },
  };
}
