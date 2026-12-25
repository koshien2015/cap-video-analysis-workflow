import { useEffect, useState } from "react";

import { EMPTY_INPUT, sameInput, type PitchInput, type PitchInputs, type Sheet } from "../../../../../shared/inputs";
import { fetchPitchInputs, messageOf, savePitchInput } from "../../../lib/api";
import { useAutosave } from "../../../lib/useAutosave";
import { inputHref } from "../../../useRoute";

type Inputs = Record<string, PitchInput>;

const of = (inputs: Inputs, id: string) => inputs[id] ?? EMPTY_INPUT;

/** この球に、まだすることが残っていないか。球種と球速は分かる球だけでよいので見ない。 */
export const isDone = (input: PitchInput) =>
  input.isPitch === false || (input.isPitch === true && input.outcome !== "");

/** 全角でも受け取る。空なら null、範囲の外や数でなければ undefined */
export function parseSpeed(text: string, [low, high]: Sheet["speedKmh"]): number | null | undefined {
  const plain = text.normalize("NFKC").trim();
  if (!plain) return null;
  const value = Number(plain);
  return Number.isFinite(value) && value >= low && value <= high ? value : undefined;
}

export function usePitchInputs(gameId: string, pitchId: string | null) {
  const [attempt, setAttempt] = useState(0);
  const [sheet, setSheet] = useState<PitchInputs | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState(pitchId);
  const {
    values: inputs,
    saving,
    failure,
    change: edit,
    retry,
    reset,
  } = useAutosave<PitchInput>({
    empty: EMPTY_INPUT,
    same: sameInput,
    save: (id, before, after) => savePitchInput(gameId, id, { before, after }),
  });
  const [speedError, setSpeedError] = useState<string | null>(null);

  useEffect(() => {
    let left = false;
    fetchPitchInputs(gameId)
      .then((found) => {
        if (left) return;
        reset(found.inputs);
        setSheet(found);
        setCurrent((id) => {
          if (id && found.pitches.some((p) => p.id === id)) return id;
          const rest = found.pitches.find((p) => !isDone(of(found.inputs, p.id)));
          return (rest ?? found.pitches[0])?.id ?? null;
        });
        setError(null);
        setSpeedError(null);
      })
      .catch((e: unknown) => {
        if (!left) setError(messageOf(e));
      });
    return () => {
      left = true;
    };
  }, [gameId, attempt, reset]);

  const change = (patch: Partial<PitchInput>) => {
    if (current) edit(current, (old) => ({ ...old, ...patch }));
  };

  const pitches = sheet?.pitches ?? [];
  const at = pitches.findIndex((p) => p.id === current);
  const pitch = pitches[at] ?? null;
  const input = of(inputs, current ?? "");
  const blocked = failure !== null || speedError !== null;

  const open = (id: string | undefined) => {
    if (!id || blocked) return;
    setCurrent(id);
    // 開き直しても同じ球に戻れるようにする。球ごとに履歴は残さず、「戻る」で前の画面へ帰れるようにする
    window.history.replaceState(null, "", inputHref(gameId, id));
  };

  return {
    sheet,
    error,
    pitch,
    input,
    place: `${at + 1} / ${pitches.length}`,
    progress: {
      confirmed: `${pitches.filter((p) => of(inputs, p.id).isPitch !== null).length} / ${pitches.length}`,
      rest: pitches.filter((p) => !isDone(of(inputs, p.id))).length,
    },
    list: pitches.map((p) => {
      const own = of(inputs, p.id);
      const state = own.isPitch === false ? "投球ではない" : isDone(own) ? "入力済み" : "未入力";
      return { id: p.id, number: p.id.replace("pitch-", ""), state, now: p.id === current };
    }),
    saving,
    failure,
    speedError,
    blocked,
    retry,
    reload: () => setAttempt((n) => n + 1),
    open,
    previous: pitches[at - 1]?.id,
    next: pitches[at + 1]?.id,
    setPitch: (isPitch: boolean) => change({ isPitch: input.isPitch === isPitch ? null : isPitch }),
    /** 結果を選べば、投球だと確かめたことになる */
    setOutcome: (outcome: string) => {
      if (input.isPitch === false) return;
      change(input.outcome === outcome ? { outcome: "" } : { outcome, isPitch: true });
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

export type InputsModel = ReturnType<typeof usePitchInputs>;
