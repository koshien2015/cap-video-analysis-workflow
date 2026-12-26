import { useEffect, useMemo, useState } from "react";

import type { PitchInput, Sheet } from "../../../../../shared/inputs";
import { gameHref, replaceHref } from "../../../useRoute";
import { CHECK } from "./at-bats";
import { ballsOf, buildList, inputOf, isAside, isLeft, keyOf, shownList, type Ball } from "./list";
import { useAtBatFixes } from "./useAtBatFixes";
import { useCaps } from "./useCaps";
import { useMatchInputs } from "./useMatchInputs";

const REFRESH_MS = 1500;

/** 全角でも受け取る。空なら null、範囲の外や数でなければ undefined */
export function parseSpeed(text: string, [low, high]: Sheet["speedKmh"]): number | null | undefined {
  const plain = text.normalize("NFKC").trim();
  if (!plain) return null;
  const value = Number(plain);
  return Number.isFinite(value) && value >= low && value <= high ? value : undefined;
}

/** 球を選ばずに開いたとき。することが残っている球、要確認の打席、最初の打席の順に探す */
export function firstOf(balls: Ball[], video: string, doubts: string[] = []): Ball | null {
  const own = balls.filter((b) => b.video === video);
  const from = own.length ? own : balls;
  return (
    from.find(isLeft) ??
    from.find((b) => doubts.includes(b.key)) ??
    from.find((b) => b.place !== null) ??
    from[0] ??
    null
  );
}

/** from より後にある球を、一回りして探す */
function after(wanted: string[], balls: Ball[], from: string | null): Ball | undefined {
  const at = balls.findIndex((b) => b.key === from);
  return [...balls.slice(at + 1), ...balls.slice(0, Math.max(0, at))].find((b) => wanted.includes(b.key));
}

interface Options {
  /** 軌道の直しから始めるか */
  fixing: boolean;
  /** コースと姿勢の計算のもとが変わった */
  onStale: () => void;
}

export function useGameScreen(game: string, pitchId: string | null, { fixing: asksFixing, onStale }: Options) {
  const { loaded, inputs, change: edit, send, ...saving } = useMatchInputs(game);
  const wanted = pitchId === null ? null : keyOf(game, pitchId);
  const [current, setCurrent] = useState(wanted);
  const [asked, setAsked] = useState(wanted);
  const [all, setAll] = useState(false);
  const [fixing, setFixing] = useState(asksFixing);
  const [askedFixing, setAskedFixing] = useState(asksFixing);
  /** リリースか捕球を直してから、コース、姿勢、平均球速をまだ計算し直していない */
  const [moved, setMoved] = useState(false);
  /** 開いてから、平均球速の変わる直しをした球 */
  const [retimed, setRetimed] = useState<ReadonlySet<string>>(new Set());
  const [speedError, setSpeedError] = useState<string | null>(null);
  const [catchError, setCatchError] = useState<string | null>(null);

  // URL が変わったら（戻る、別の画面から来たなど）、その球にする
  if (asked !== wanted) {
    setAsked(wanted);
    setCurrent(wanted);
    setSpeedError(null);
    setCatchError(null);
  }
  if (askedFixing !== asksFixing) {
    setAskedFixing(asksFixing);
    if (asksFixing) setFixing(true);
  }

  const match = loaded?.match ?? null;
  const list = useMemo(() => (loaded ? buildList(loaded.match, loaded.sheets, inputs) : []), [loaded, inputs]);
  const balls = ballsOf(list);
  /** 要確認の打席の、最初の球 */
  const doubts = (match?.rows ?? []).flatMap((r) =>
    r.status === CHECK && r.pitches[0] ? [keyOf(r.pitches[0].video, r.pitches[0].id)] : [],
  );
  const ball = balls.find((b) => b.key === current) ?? firstOf(balls, game, doubts);
  const shown = shownList(list, all, ball?.key ?? null);
  const order = ballsOf(shown);
  const at = order.findIndex((b) => b.key === ball?.key);
  const sheet = ball ? loaded?.sheets[ball.video] : undefined;
  const pitch = sheet?.pitches.find((p) => p.id === ball?.id);
  const block = shown.flatMap((v) => v.blocks).find((b) => b.balls.some((x) => x.key === ball?.key));
  const row = block?.row ?? null;
  const input = inputOf(inputs, ball?.key ?? "");
  const caps = useCaps(ball?.video ?? null, fixing, match, onStale);
  const atBats = useAtBatFixes(match, send);
  const blocked = saving.failure !== null || caps.failure !== null || speedError !== null;

  // 続けて直している間は待ち、手が止まってから計算し直す
  const stale = caps.saving === "saved" || (moved && saving.saving === "saved");
  useEffect(() => {
    if (!stale) return;
    const timer = setTimeout(() => {
      setMoved(false);
      onStale();
    }, REFRESH_MS);
    return () => clearTimeout(timer);
  }, [stale, onStale]);

  const [video, id] = [ball?.video, ball?.id];
  useEffect(() => {
    if (video && id && (video !== game || id !== pitchId)) replaceHref(gameHref(video, id));
  }, [video, id, game, pitchId]);

  const open = (next: Ball | undefined) => {
    if (!next || blocked) return;
    setCurrent(next.key);
    setCatchError(null);
    replaceHref(gameHref(next.video, next.id));
  };
  const change = (patch: Partial<PitchInput>) => {
    if (ball) edit(ball.key, (old) => ({ ...old, ...patch }));
  };
  /** 平均球速が変わる直し */
  const retime = (patch: Partial<PitchInput>) => {
    if (!ball) return;
    setMoved(true);
    setRetimed((old) => new Set(old).add(ball.key));
    change(patch);
  };
  const reaches = (outcome: string) => sheet?.outcomes.find((o) => o.key === outcome)?.reaches ?? true;
  const release = input.release ?? pitch?.release ?? null;

  return {
    ...saving,
    /** 入力も打席の直しも捨てて、読み直す */
    reload: () => {
      atBats.forget();
      saving.reload();
    },
    match,
    /** 隠している球も含む、撮った順の全部の球 */
    balls,
    atBats,
    caps,
    /** 動画の代わりに、軌道の直しを出しているか */
    fixing,
    toggleFixing: () => !caps.failure && setFixing((on) => !on),
    broken: loaded?.broken ?? {},
    list: shown,
    ball,
    sheet,
    pitch,
    input,
    /** 選んだ球の打席と、映像をまたいだその全部の球 */
    row,
    mates: row ? balls.filter((b) => b.place !== null && row.pitches.some((p) => keyOf(p.video, p.id) === b.key)) : [],
    left: balls.filter(isLeft).length,
    aside: balls.filter(isAside).length,
    all,
    setAll,
    blocked,
    speedError,
    catchError,
    /** 直しに合わせた平均球速を、まだ計算し終えていないか */
    retiming: (ready: boolean) => ball !== null && retimed.has(ball.key) && (moved || !ready),
    release,
    /** 捕手まで届く結果か */
    reaches: reaches(input.outcome),
    open,
    pick: (key: string) => open(balls.find((b) => b.key === key)),
    previous: order[at - 1],
    next: order[at + 1],
    doubts: doubts.length,
    /** 今の打席より後の、要確認の打席。無ければ最初から探す */
    nextDoubt: after(doubts, balls, row?.pitches[0] ? keyOf(row.pitches[0].video, row.pitches[0].id) : null),
    nextLeft: [...order.slice(at + 1), ...order.slice(0, Math.max(0, at))].find(isLeft),
    setPitch: (isPitch: boolean) => change({ isPitch: input.isPitch === isPitch ? null : isPitch }),
    /** 結果を選べば、投球だと確かめたことになる */
    setOutcome: (outcome: string) => {
      if (input.isPitch === false) return;
      const next = input.isPitch && input.outcome === outcome ? "" : outcome;
      (reaches(input.outcome) === reaches(next) ? change : retime)(
        next ? { outcome: next, isPitch: true } : { outcome: "" },
      );
    },
    setType: (value: string) => change({ pitchType: value === "" ? null : Number(value) }),
    setMemo: (memo: string) => change({ memo: memo.trim() }),
    setSpeed: (text: string) => {
      if (!sheet) return;
      const speed = parseSpeed(text, sheet.speedKmh);
      setSpeedError(speed === undefined ? `${sheet.speedKmh.join("〜")} の数で入れてください` : null);
      if (speed !== undefined) change({ speed });
    },
    setRelease: (release: number | null) => retime({ release }),
    setCaught: (caught: PitchInput["caught"]) => {
      // 練習と投球ではない区間は、分析に使わない
      if (!ball || isAside(ball)) return;
      const early = typeof caught === "number" && release !== null && caught <= release;
      setCatchError(early ? "捕球は、リリースより後のコマで決めてください" : null);
      if (!early) retime({ caught });
    },
  };
}

export type ScreenModel = ReturnType<typeof useGameScreen>;
