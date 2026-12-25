import { useState } from "react";

import type { AtBatSheet, ScorebookLink } from "../../../../../shared/at-bats";
import ui from "../../ui/ui.module.css";
import type { AtBatsModel } from "./useAtBats";

export const HALVES = { top: "表", bottom: "裏" };
const HALF_KEYS = ["top", "bottom"] as const;

const nameOf = (link: ScorebookLink) =>
  `${link.playedOn} ${link.top} 対 ${link.bottom}、${link.inning}回${HALVES[link.half]}から`;

export function Scorebook({ sheet, model }: { sheet: AtBatSheet; model: AtBatsModel }) {
  const [scorebook, setScorebook] = useState(sheet.links.length ? "" : sheet.scorebook);
  const [half, setHalf] = useState<"" | "top" | "bottom">("");
  const [inning, setInning] = useState("1");
  const [fromPitch, setFromPitch] = useState("");
  const ready = scorebook.trim() !== "" && half !== "" && Number(inning) >= 1;

  const submit = async () => {
    if (!half || !ready) return;
    const done = await model.link({ scorebook: scorebook.trim(), half, inning: Number(inning), fromPitch });
    if (done) setScorebook("");
  };

  return (
    <section className={ui.card}>
      <h2>スコアブック</h2>
      {sheet.links.length === 0 && (
        <p>結び付けていません。cap-scorebook.com の記録があれば、打者の名前と打席の結果を付けられます。</p>
      )}
      {sheet.links.length > 0 && (
        <ul>
          {sheet.links.map((link) => (
            <li key={link.fromPitch}>
              {nameOf(link)}
              {link.fromPitch && `（${link.fromPitch} から先）`}{" "}
              <button type="button" disabled={model.busy} onClick={() => model.unlink(link.fromPitch)}>
                外す
              </button>
            </li>
          ))}
        </ul>
      )}
      <details open={sheet.links.length === 0}>
        <summary>{sheet.links.length ? "結び付けを変える、途中から別の攻撃を足す" : "結び付ける"}</summary>
        <form
          className={ui.filters}
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <label className={ui.field}>
            試合の URL{scorebook !== "" && scorebook === sheet.scorebook && "（同じ試合の映像から引き継ぎ）"}
            <input value={scorebook} maxLength={500} size={36} onChange={(e) => setScorebook(e.target.value)} />
          </label>
          <label>
            映っている攻撃
            <select value={half} onChange={(e) => setHalf(HALF_KEYS.find((k) => k === e.target.value) ?? "")}>
              <option value="">選ぶ</option>
              {HALF_KEYS.map((key) => (
                <option key={key} value={key}>
                  {HALVES[key]}
                </option>
              ))}
            </select>
          </label>
          <label className={ui.field}>
            最初の回
            <input type="number" min={1} max={99} value={inning} onChange={(e) => setInning(e.target.value)} />
          </label>
          <label>
            当てはめる球
            <select value={fromPitch} onChange={(e) => setFromPitch(e.target.value)}>
              <option value="">最初から</option>
              {sheet.pitches.slice(1).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.id} から
                </option>
              ))}
            </select>
          </label>
          <button type="submit" className={ui.primary} disabled={!ready || model.busy}>
            結び付ける
          </button>
        </form>
        <p className={ui.sub}>
          スコアブックは読むだけで、送るのは試合の ID
          だけ。1本の動画で攻守が入れ替わるときは、入れ替わる球を選んで足す。
        </p>
      </details>
    </section>
  );
}
