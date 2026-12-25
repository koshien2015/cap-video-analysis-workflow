import { useState, type RefObject } from "react";

import type { SheetPitch } from "../../../../../shared/inputs";
import { frameAt, timeOf } from "../../../lib/clip";

/** リリースの少し前から見せる */
const LEAD_SEC = 0.7;

function move(film: HTMLVideoElement, sec: number, rate = film.playbackRate) {
  film.currentTime = sec;
  film.playbackRate = rate;
}

/** 球を移っても変えない見方 */
export function useClipView() {
  const [speed, setSpeed] = useState(0.5);
  const [zoomed, setZoomed] = useState(false);
  return { speed, setSpeed, zoomed, toggleZoom: () => setZoomed((on) => !on) };
}
export type ClipView = ReturnType<typeof useClipView>;

/** 1球の映像を動かす。姿勢とコースの軌道は、この映像の時刻に合わせる。 */
export function useClip(
  video: RefObject<HTMLVideoElement | null>,
  pitch: SheetPitch,
  fps: number,
  release: number | null,
  view: ClipView,
) {
  const [playing, setPlaying] = useState(false);
  const [missing, setMissing] = useState(false);
  /** 映像が無いときに、つまみだけで動かす時刻 */
  const [manual, setManual] = useState(release === null ? 0 : (release - pitch.startFrame) / fps);
  const length = (pitch.endFrame - pitch.startFrame) / fps;

  const now = () => frameAt(video.current?.currentTime ?? manual, fps, pitch);
  const seek = (sec: number) => {
    setManual(sec);
    const film = video.current;
    if (!film) return;
    film.pause();
    move(film, sec);
  };
  const show = (frame: number) =>
    seek(timeOf(Math.min(pitch.endFrame - 1, Math.max(pitch.startFrame, frame)), fps, pitch));
  // 次の球へ移ると再生は途中で断られる。止まるだけなので知らせない
  const play = () => void video.current?.play().catch(() => undefined);
  const replay = (rate = view.speed) => {
    const film = video.current;
    if (!film) return;
    move(film, release === null ? 0 : Math.max(0, (release - pitch.startFrame) / fps - LEAD_SEC), rate);
    play();
  };

  return {
    playing,
    missing,
    manual,
    length,
    now,
    seek,
    toggle: () => {
      const film = video.current;
      if (playing) film?.pause();
      else if (film?.ended) replay();
      else play();
    },
    replay: () => replay(),
    step: (by: number) => show(now() + by),
    showRelease: () => release !== null && show(release),
    setSpeed: (rate: number) => {
      view.setSpeed(rate);
      replay(rate);
    },
    events: {
      onPlay: () => setPlaying(true),
      onPause: () => setPlaying(false),
      onEnded: () => setPlaying(false),
      onError: () => setMissing(true),
      onLoadedMetadata: () => {
        setMissing(false);
        replay();
      },
    },
  };
}
export type ClipModel = ReturnType<typeof useClip>;
