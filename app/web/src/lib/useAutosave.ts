import { useCallback, useEffect, useRef, useState } from "react";

import { messageOf } from "./api";

type Values<T> = Record<string, T>;

interface Options<T> {
  empty: T;
  same: (a: T, b: T) => boolean;
  /** 保存し、保存した後の内容を返す。before は、サーバーが持っていると分かっている内容 */
  save: (id: string, before: T, after: T) => Promise<T>;
}

/** 直すたびに、1球ずつ順に保存する。送っている間の直しも、続けて送る。 */
export function useAutosave<T>({ empty, same, save }: Options<T>) {
  const [values, setValues] = useState<Values<T>>({});
  const [saving, setSaving] = useState<"none" | "saving" | "saved">("none");
  const [failure, setFailure] = useState<string | null>(null);
  /** 画面の内容と、サーバーが持っていると分かっている内容。違う球が、まだ保存していない球 */
  const latest = useRef<Values<T>>({});
  const kept = useRef<Values<T>>({});
  /** 球ごとの、最後に直すか保存し終えた順番 */
  const touched = useRef<Record<string, number>>({});
  const clock = useRef(0);
  const sending = useRef(false);
  const how = useRef({ empty, same, save });
  useEffect(() => {
    how.current = { empty, same, save };
  });

  const unsaved = failure !== null || saving === "saving";
  useEffect(() => {
    if (!unsaved) return;
    const stay = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [unsaved]);

  const reset = useCallback((found: Values<T>) => {
    latest.current = kept.current = found;
    touched.current = {};
    setValues(found);
    setFailure(null);
    setSaving("none");
  }, []);

  const mark = useCallback(() => clock.current, []);
  /** 読み直した分だけを入れ替える。since（読み始めたときの mark）より後に直した球と、まだ保存していない球は残す */
  const merge = useCallback((found: Values<T>, since: number) => {
    const fresh = Object.fromEntries(
      Object.entries(found).filter(
        ([id]) => (touched.current[id] ?? 0) <= since && latest.current[id] === kept.current[id],
      ),
    );
    latest.current = { ...latest.current, ...fresh };
    kept.current = { ...kept.current, ...fresh };
    setValues(latest.current);
  }, []);

  const flush = useCallback(async () => {
    if (sending.current) return;
    sending.current = true;
    setSaving("saving");
    setFailure(null);
    try {
      for (;;) {
        const { empty: none, same: equal, save: send } = how.current;
        const of = (all: Values<T>, id: string) => all[id] ?? none;
        const id = Object.keys(latest.current).find((k) => !equal(of(latest.current, k), of(kept.current, k)));
        if (!id) break;
        const after = of(latest.current, id);
        const result = await send(id, of(kept.current, id), after);
        kept.current = { ...kept.current, [id]: result };
        touched.current[id] = ++clock.current;
        if (latest.current[id] === after) latest.current = { ...latest.current, [id]: result };
      }
      setSaving("saved");
    } catch (e) {
      setFailure(messageOf(e));
      setSaving("none");
    } finally {
      sending.current = false;
    }
  }, []);

  const change = (id: string, edit: (old: T) => T) => {
    const old = latest.current[id] ?? empty;
    const next = edit(old);
    if (same(old, next)) return;
    latest.current = { ...latest.current, [id]: next };
    touched.current[id] = ++clock.current;
    setValues(latest.current);
    void flush();
  };

  return { values, saving, failure, change, retry: () => void flush(), reset, mark, merge };
}
