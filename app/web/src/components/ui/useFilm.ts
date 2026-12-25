import { useEffect, useState, type RefObject } from "react";
import { flushSync } from "react-dom";

import type { Motion } from "../../../../shared/motion";
import { fetchMotion, messageOf } from "../../lib/api";

export type Layer = "pose" | "cap";
const KEY = "film-layers";
const ALL: Record<Layer, boolean> = { pose: true, cap: true };

function stored(): Record<Layer, boolean> {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (typeof found !== "object" || found === null) return ALL;
    return { pose: !("pose" in found) || found.pose !== false, cap: !("cap" in found) || found.cap !== false };
  } catch {
    return ALL; // 保存できないブラウザの設定でも、映像は見られるようにする
  }
}

/** 重ねるものの選び方。どの画面でも、次に開いたときも同じにする。 */
export function useLayers() {
  const [layers, setLayers] = useState(stored);
  const toggle = (layer: Layer) => {
    const next = { ...layers, [layer]: !layers[layer] };
    setLayers(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      // 覚えられないだけなので、知らせない
    }
  };
  return { layers, toggle };
}

export function useMotion(game: string, pitch: string) {
  const [motion, setMotion] = useState<Motion | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let current = true;
    fetchMotion(game, pitch).then(
      (found) => current && setMotion(found),
      (e: unknown) => current && setError(messageOf(e)),
    );
    return () => {
      current = false;
    };
  }, [game, pitch]);
  return { motion, error };
}

/** 今映っているコマの時刻（秒）。まだ映っていなければ null */
export function useShownSec(video: RefObject<HTMLVideoElement | null>): number | null {
  const [sec, setSec] = useState<number | null>(null);
  useEffect(() => {
    const film = video.current;
    if (!film) return;
    // 重ねるものより先に映像が映っていると、動かすまで知らせが来ない
    if (film.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) setSec(film.currentTime);
    if ("requestVideoFrameCallback" in film) {
      // currentTime は映像より先に進むことがあるので、映ったコマの時刻をもらう
      let id = film.requestVideoFrameCallback(function shown(_now, { mediaTime }) {
        // 同じ描画に間に合わせないと、骨格が1コマ遅れて見える
        flushSync(() => setSec(mediaTime));
        id = film.requestVideoFrameCallback(shown);
      });
      return () => film.cancelVideoFrameCallback(id);
    }
    const old: HTMLVideoElement = film;
    const read = () => setSec(old.currentTime);
    const events = ["loadeddata", "timeupdate", "seeked"];
    events.forEach((name) => old.addEventListener(name, read));
    return () => events.forEach((name) => old.removeEventListener(name, read));
  }, [video]);
  return sec;
}
