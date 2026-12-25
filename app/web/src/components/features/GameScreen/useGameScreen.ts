import { useEffect, useMemo, useState } from "react";

import type { PitchInput, Sheet } from "../../../../../shared/inputs";
import { gameHref, replaceHref } from "../../../useRoute";
import { ballsOf, buildList, inputOf, isAside, isLeft, keyOf, shownList, type Ball } from "./list";
import { useMatchInputs } from "./useMatchInputs";

/** 全角でも受け取る。空なら null、範囲の外や数でなければ undefined */
export function parseSpeed(text: string, [low, high]: Sheet["speedKmh"]): number | null | undefined {
  const plain = text.normalize("NFKC").trim();
  if (!plain) return null;
  const value = Number(plain);
  return Number.isFinite(value) && value >= low && value <= high ? value : undefined;
}

/** 球を選ばずに開いたとき。することが残っている球から始め、無ければ最初の打席の球 */
export function firstOf(balls: Ball[], video: string): Ball | null {
  const own = balls.filter((b) => b.video === video);
  const from = own.length ? own : balls;
  return from.find(isLeft) ?? from.find((b) => b.place !== null) ?? from[0] ?? null;
}

export function useGameScreen(game: string, pitchId: string | null) {
  const { loaded, inputs, change: edit, ...saving } = useMatchInputs(game);
  const wanted = pitchId === null ? null : keyOf(game, pitchId);
  const [current, setCurrent] = useState(wanted);
  const [asked, setAsked] = useState(wanted);
  const [all, setAll] = useState(false);
  const [speedError, setSpeedError] = useState<string | null>(null);

  // URL が変わったら（戻る、別の画面から来たなど）、その球にする
  if (asked !== wanted) {
    setAsked(wanted);
    setCurrent(wanted);
    setSpeedError(null);
  }

  const list = useMemo(() => (loaded ? buildList(loaded.match, loaded.sheets, inputs) : []), [loaded, inputs]);
  const balls = ballsOf(list);
  const ball = balls.find((b) => b.key === current) ?? firstOf(balls, game);
  const shown = shownList(list, all, ball?.key ?? null);
  const order = ballsOf(shown);
  const at = order.findIndex((b) => b.key === ball?.key);
  const sheet = ball ? loaded?.sheets[ball.video] : undefined;
  const pitch = sheet?.pitches.find((p) => p.id === ball?.id);
  const block = shown.flatMap((v) => v.blocks).find((b) => b.balls.some((x) => x.key === ball?.key));
  const row = block?.row ?? null;
  const input = inputOf(inputs, ball?.key ?? "");
  const blocked = saving.failure !== null || speedError !== null;

  const [video, id] = [ball?.video, ball?.id];
  useEffect(() => {
    if (video && id && (video !== game || id !== pitchId)) replaceHref(gameHref(video, id));
  }, [video, id, game, pitchId]);

  const open = (next: Ball | undefined) => {
    if (!next || blocked) return;
    setCurrent(next.key);
    replaceHref(gameHref(next.video, next.id));
  };
  const change = (patch: Partial<PitchInput>) => {
    if (ball) edit(ball.key, (old) => ({ ...old, ...patch }));
  };

  return {
    ...saving,
    match: loaded?.match ?? null,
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
    open,
    pick: (key: string) => open(balls.find((b) => b.key === key)),
    previous: order[at - 1],
    next: order[at + 1],
    nextLeft: [...order.slice(at + 1), ...order.slice(0, Math.max(0, at))].find(isLeft),
    setPitch: (isPitch: boolean) => change({ isPitch: input.isPitch === isPitch ? null : isPitch }),
    /** 結果を選べば、投球だと確かめたことになる */
    setOutcome: (outcome: string) => {
      if (input.isPitch === false) return;
      change(input.isPitch && input.outcome === outcome ? { outcome: "" } : { outcome, isPitch: true });
    },
    setType: (value: string) => change({ pitchType: value === "" ? null : Number(value) }),
    setMemo: (memo: string) => change({ memo: memo.trim() }),
    setSpeed: (text: string) => {
      if (!sheet) return;
      const speed = parseSpeed(text, sheet.speedKmh);
      setSpeedError(speed === undefined ? `${sheet.speedKmh.join("〜")} の数で入れてください` : null);
      if (speed !== undefined) change({ speed });
    },
    setRelease: (release: number | null) => change({ release }),
  };
}

export type ScreenModel = ReturnType<typeof useGameScreen>;
