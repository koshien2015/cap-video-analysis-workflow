import { useState } from "react";

import type { MatchSheet, MatchVideo, ScorebookLink } from "../../../../../shared/at-bats";
import { HALVES } from "../../../lib/pitches";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import type { ScreenModel } from "./useGameScreen";

const HALF_KEYS = ["top", "bottom"] as const;

const nameOf = (link: ScorebookLink) =>
  `${link.playedOn} ${link.top} 対 ${link.bottom}、${link.inning}回${HALVES[link.half]}から`;

interface Props {
  match: MatchSheet;
  video: MatchVideo;
  pitches: string[];
  model: ScreenModel;
}

export function Scorebook({ match, video, pitches, model }: Props) {
  const { id, links } = video;
  const [scorebook, setScorebook] = useState(links.length ? "" : match.scorebook);
  const [half, setHalf] = useState<"" | "top" | "bottom">("");
  const [inning, setInning] = useState("1");
  const [fromPitch, setFromPitch] = useState("");
  const ready = scorebook.trim() !== "" && half !== "" && Number(inning) >= 1;
  const follows = match.videos.slice(0, match.videos.indexOf(video)).some((v) => v.links.length > 0);

  const submit = async () => {
    if (!half || !ready) return;
    const wanted = { scorebook: scorebook.trim(), half, inning: Number(inning), fromPitch };
    if (await model.atBats.link(id, wanted)) setScorebook("");
  };

  return (
    <details className={styles.tool}>
      <summary>
        スコアブック{" "}
        <span className={ui.sub}>
          {links.length ? "結び付け済み" : follows ? "前の映像の続き" : "結び付けていない"}
        </span>
      </summary>
      {links.length === 0 && (
        <p className={ui.sub}>
          {follows
            ? "前の映像に結び付けた打順を、続けて当てはめている。攻撃の側が変わるときだけ結び付ける。"
            : "cap-scorebook.com の記録があれば、打者の名前と打席の結果を付けられる。"}
        </p>
      )}
      {links.length > 0 && (
        <ul>
          {links.map((link) => (
            <li key={link.fromPitch}>
              {nameOf(link)}
              {link.fromPitch && `（${link.fromPitch} から先）`}{" "}
              <button type="button" disabled={model.busy} onClick={() => model.atBats.unlink(id, link.fromPitch)}>
                外す
              </button>
            </li>
          ))}
        </ul>
      )}
      <form
        className={styles.form}
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <label className={ui.field}>
          試合の URL{scorebook !== "" && scorebook === match.scorebook && "（同じ試合の映像から引き継ぎ）"}
          <input value={scorebook} maxLength={500} onChange={(e) => setScorebook(e.target.value)} />
        </label>
        <label className={ui.field}>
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
        <label className={ui.field}>
          当てはめる球
          <select value={fromPitch} onChange={(e) => setFromPitch(e.target.value)}>
            <option value="">最初から</option>
            {pitches.slice(1).map((pitch) => (
              <option key={pitch} value={pitch}>
                {pitch} から
              </option>
            ))}
          </select>
        </label>
        <button type="submit" className={ui.primary} disabled={!ready || model.busy}>
          結び付ける
        </button>
      </form>
      <p className={ui.sub}>
        スコアブックは読むだけで、送るのは試合の ID だけ。1本の動画で攻守が入れ替わるときは、入れ替わる球を選んで足す。
      </p>
    </details>
  );
}
