import { useCallback, useEffect, useState } from "react";

import { samePoints, type CapPitch, type CapPoint, type Caps } from "../../../../../shared/caps";
import { capFrameSrc, fetchCaps, messageOf, saveCaps } from "../../../lib/api";
import { useAutosave } from "../../../lib/useAutosave";
import { useJobs } from "../../../lib/useJobs";
import { capsHref } from "../../../useRoute";
import { bounceOf, erase, lackOf, place, startOf, toggleBounce } from "./points";

const NONE: CapPoint[] = [];
const stateOf = (pitch: CapPitch, read: CapPoint[]): "読んだ" | "モデル" | "まだ" =>
  read.length ? "読んだ" : pitch.auto.length ? "モデル" : "まだ";
/** 最初に見せるコマ。ベースに届くまでに4コマほど押せる所 */
const openingOf = (pitch: CapPitch) =>
  pitch.frames.find((f) => f >= (pitch.arrival ?? 0) - 6) ?? pitch.frames[0] ?? null;

export function useCaps(gameId: string, pitchId: string | null) {
  const [sheet, setSheet] = useState<Caps | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState(pitchId);
  const [chosen, setChosen] = useState<number | null>(null);
  const { values, saving, failure, change, retry, reset } = useAutosave<CapPoint[]>({
    empty: NONE,
    same: samePoints,
    save: (id, before, after) => saveCaps(gameId, id, { before, after }),
  });

  const load = useCallback(async () => {
    try {
      const found = await fetchCaps(gameId);
      reset(found.read);
      setSheet(found);
      setCurrent((id) => {
        if (id && found.pitches.some((p) => p.id === id)) return id;
        const rest = found.pitches.find((p) => stateOf(p, found.read[p.id] ?? NONE) === "まだ");
        return (rest ?? found.pitches[0])?.id ?? null;
      });
      setError(null);
    } catch (e) {
      setError(messageOf(e));
    }
  }, [gameId, reset]);
  useEffect(() => {
    // 読み終わってから状態を変えるので、描き直しは続かない
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const { jobs, error: jobError, start, stop } = useJobs(load);
  const job = jobs.find((j) => j.game === gameId && (j.kind === "caps" || j.state !== "failed")) ?? null;

  const pitches = sheet?.pitches ?? [];
  const at = pitches.findIndex((p) => p.id === current);
  const pitch = pitches[at] ?? null;
  const read = values[current ?? ""] ?? NONE;
  const points = pitch ? startOf(read, pitch) : NONE;
  const frames = pitch?.frames ?? [];
  const frame = pitch && (chosen !== null && frames.includes(chosen) ? chosen : openingOf(pitch));
  const position = frames.indexOf(frame ?? -1);

  useEffect(() => {
    // コマを送ったときに待たせないよう、この球の画像を先に読んでおく
    for (const f of pitch?.frames ?? []) new Image().src = capFrameSrc(gameId, pitch?.id ?? "", f);
  }, [gameId, pitch]);

  const list = pitches.map((p) => ({
    id: p.id,
    number: p.id.replace("pitch-", ""),
    state: stateOf(p, values[p.id] ?? NONE),
    now: p.id === current,
  }));
  const open = (id: string | undefined) => {
    if (!id || failure) return;
    setCurrent(id);
    setChosen(null);
    window.history.replaceState(null, "", capsHref(gameId, id));
  };
  const edit = (how: (old: CapPoint[]) => CapPoint[]) => pitch && change(pitch.id, (old) => how(startOf(old, pitch)));
  const step = (by: number) => {
    const next = frames[position + by];
    if (next !== undefined) setChosen(next);
  };

  return {
    sheet,
    error,
    pitch,
    points,
    list,
    frame,
    src: pitch && frame !== null ? capFrameSrc(gameId, pitch.id, frame) : null,
    point: points.find((p) => p.frame === frame) ?? null,
    bounce: bounceOf(points),
    lack: sheet && pitch ? lackOf(points, pitch.arrival, sheet.extend) : null,
    fromModel: read.length === 0 && points.length > 0,
    isRead: read.length > 0,
    place: `${at + 1} / ${pitches.length}`,
    rest: list.filter((p) => p.state === "まだ").length,
    saving,
    failure,
    retry,
    reload: () => void load(),
    open,
    previous: pitches[at - 1]?.id,
    next: pitches[at + 1]?.id,
    /** この球より後で、まだ決まっていない球。無ければ最初から探す */
    unread: [...list.slice(at + 1), ...list.slice(0, Math.max(0, at))].find((p) => p.state === "まだ")?.id,
    show: setChosen,
    step,
    put: (x: number, y: number) => {
      if (frame === null || failure) return;
      edit((old) => place(old, frame, x, y));
      step(1);
    },
    erase: () => frame !== null && !failure && edit((old) => erase(old, frame)),
    toggleBounce: () => frame !== null && !failure && edit((old) => toggleBounce(old, frame)),
    forget: () => pitch && !failure && change(pitch.id, () => NONE),
    job,
    jobError,
    active: job !== null && job.state !== "failed",
    track: () => void start(gameId, "caps"),
    stop: () => void stop(gameId),
  };
}

export type CapsModel = ReturnType<typeof useCaps>;
