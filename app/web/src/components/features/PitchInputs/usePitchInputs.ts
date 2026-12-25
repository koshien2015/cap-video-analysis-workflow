import { useCallback, useEffect, useRef, useState } from "react";

import { EMPTY_INPUT, sameInput, type PitchInput, type PitchInputs, type Sheet } from "../../../../../shared/inputs";
import { fetchPitchInputs, messageOf, savePitchInput } from "../../../lib/api";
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
  const [inputs, setInputs] = useState<Inputs>({});
  const [saving, setSaving] = useState<"none" | "saving" | "saved">("none");
  const [failure, setFailure] = useState<string | null>(null);
  const [speedError, setSpeedError] = useState<string | null>(null);
  /** 画面の内容と、サーバーが持っていると分かっている内容。違う球が、まだ保存していない球 */
  const latest = useRef<Inputs>({});
  const kept = useRef<Inputs>({});
  const sending = useRef(false);

  useEffect(() => {
    let left = false;
    fetchPitchInputs(gameId)
      .then((found) => {
        if (left) return;
        latest.current = kept.current = found.inputs;
        setInputs(found.inputs);
        setSheet(found);
        setCurrent((id) => {
          if (id && found.pitches.some((p) => p.id === id)) return id;
          const rest = found.pitches.find((p) => !isDone(of(found.inputs, p.id)));
          return (rest ?? found.pitches[0])?.id ?? null;
        });
        setError(null);
        setFailure(null);
        setSpeedError(null);
        setSaving("none");
      })
      .catch((e: unknown) => {
        if (!left) setError(messageOf(e));
      });
    return () => {
      left = true;
    };
  }, [gameId, attempt]);

  const unsaved = failure !== null || saving === "saving";
  useEffect(() => {
    if (!unsaved) return;
    const stay = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [unsaved]);

  /** 保存していない球を、1つずつ順に送る。送っている間の直しも、続けて送る。 */
  const flush = useCallback(async () => {
    if (sending.current) return;
    sending.current = true;
    setSaving("saving");
    setFailure(null);
    try {
      for (;;) {
        const id = Object.keys(latest.current).find((k) => !sameInput(of(latest.current, k), of(kept.current, k)));
        if (!id) break;
        const after = of(latest.current, id);
        const result = await savePitchInput(gameId, id, { before: of(kept.current, id), after });
        kept.current = { ...kept.current, [id]: result };
        if (latest.current[id] === after) latest.current = { ...latest.current, [id]: result };
      }
      setSaving("saved");
    } catch (e) {
      setFailure(messageOf(e));
      setSaving("none");
    } finally {
      sending.current = false;
    }
  }, [gameId]);

  const change = (patch: Partial<PitchInput>) => {
    if (!current) return;
    const old = of(latest.current, current);
    const next = { ...old, ...patch };
    if (sameInput(old, next)) return;
    latest.current = { ...latest.current, [current]: next };
    setInputs(latest.current);
    void flush();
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
    retry: () => void flush(),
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
