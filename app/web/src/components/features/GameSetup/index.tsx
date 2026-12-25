import { useState } from "react";

import ui from "../../ui/ui.module.css";
import { VideoPicker } from "../../ui/VideoPicker";
import { Analysis } from "./Analysis";
import styles from "./index.module.css";
import { Pitchers } from "./Pitchers";
import { Positions } from "./Positions";
import { useAnalysis, type AnalysisModel } from "./useAnalysis";
import { useGameSetup, type SetupModel } from "./useGameSetup";

function MissingVideo({ gameId, name, model }: { gameId: string; name: string | null; model: SetupModel }) {
  const [path, setPath] = useState("");
  return (
    <section className={`${ui.card} ${ui.alert}`}>
      <h2>動画が見つかりません</h2>
      <p>
        {name ? `${name} が前の場所にありません。` : "この試合の動画の場所が分かりません。"}
        位置を決めるには、同じ動画を選び直してください。
      </p>
      <VideoPicker path={path} onPick={setPath} own={gameId} />
      <button type="button" disabled={!path} onClick={() => void model.relocate(path)}>
        この動画を使う
      </button>
    </section>
  );
}

function SaveBar({ model, analysis }: { model: SetupModel; analysis: AnalysisModel }) {
  const { state, dirty, warnings, failure } = model;
  return (
    <div className={styles.save}>
      {failure && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>
            <strong>保存できていません。</strong> {failure}
          </p>
          <button type="button" onClick={model.reload}>
            直しを捨てて読み直す
          </button>
        </div>
      )}
      {warnings.length > 0 ? (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>保存する前に確かめてください。</p>
          <ul>
            {warnings.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
          <div className={ui.row}>
            <button type="button" className={ui.primary} onClick={() => void analysis.agree()}>
              このまま{analysis.follows ? "保存して解析する" : "保存する"}
            </button>
            <button type="button" onClick={model.dismiss}>
              直しに戻る
            </button>
          </div>
        </div>
      ) : (
        <div className={ui.row}>
          <button
            type="button"
            className={analysis.offered ? undefined : ui.primary}
            disabled={!dirty || state === "saving" || analysis.active}
            onClick={() => void analysis.submit(false)}
          >
            保存する
          </button>
          {analysis.offered && (
            <button
              type="button"
              className={ui.primary}
              disabled={!analysis.ready || state === "saving"}
              onClick={() => void analysis.submit(true)}
            >
              {dirty ? "保存して解析する" : analysis.label}
            </button>
          )}
          <span role="status">
            {analysis.hint ??
              (state === "saving"
                ? "保存しています…"
                : dirty
                  ? "まだ保存していません"
                  : state === "saved" && "保存しました")}
          </span>
        </div>
      )}
    </div>
  );
}

export function GameSetup({ gameId }: { gameId: string }) {
  const model = useGameSetup(gameId);
  const analysis = useAnalysis(gameId, model);
  const { settings, draft, error } = model;
  return (
    <div className={ui.page}>
      <h1 className={styles.title}>{gameId} の設定</h1>
      {error && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>{error}</p>
          <button type="button" onClick={model.reload}>
            もう一度読み込む
          </button>
        </div>
      )}
      {!settings && !error && <p role="status">読み込んでいます…</p>}
      {settings && draft && (
        <>
          {settings.video?.found ? (
            <Positions gameId={gameId} video={settings.video} values={draft} onChange={model.change} />
          ) : (
            <MissingVideo gameId={gameId} name={settings.video?.name ?? null} model={model} />
          )}
          <section className={ui.card}>
            <h2>映像</h2>
            <p>{settings.video?.path ?? "場所が分かりません"}</p>
            <p className={ui.sub}>
              日付と会場は試合ごとに持つ。<a href="#/">試合の一覧</a>で直す。
            </p>
          </section>
          <Pitchers gameId={gameId} model={model} />
          <Analysis gameId={gameId} model={model} analysis={analysis} />
          <SaveBar model={model} analysis={analysis} />
        </>
      )}
    </div>
  );
}
