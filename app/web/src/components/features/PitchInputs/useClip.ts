import { useState, type RefObject } from "react";

import type { SheetPitch } from "../../../../../shared/inputs";
import { frameAt, timeOf } from "../../../lib/clip";

/** リリースの少し前から見せる */
const LEAD_SEC = 0.7;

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
