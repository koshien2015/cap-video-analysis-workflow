import { useEffect, useRef } from "react";

import type { Dashboard } from "../../../../../shared/analysis";
import type { Sheet, SheetPitch } from "../../../../../shared/inputs";
import ui from "../../ui/ui.module.css";
import { useDashboardData } from "../DashboardData/useDashboardData";
import { Course, Facts, Pose } from "./Analysis";
import styles from "./index.module.css";
import { InputPanel } from "./InputPanel";
import type { Ball } from "./list";
import { batterOf, inningOf, PitchList } from "./PitchList";
import { useBallView } from "./useBallView";
import { useClip, useClipView, type ClipView } from "./useClip";
import { useGameScreen, type ScreenModel } from "./useGameScreen";
import { isTyping, Release, Viewer } from "./Viewer";

const SAVING = { none: "選ぶたびに保存します", saving: "保存しています…", saved: "保存しました" };

function Title({ model, ball }: { model: ScreenModel; ball: Ball }) {
  const { row } = model;
  const about = row
    ? [inningOf(row), batterOf(row), row.side, ball.place && `${ball.place}球目`, ball.count && ball.count.join("-")]
    : [ball.state];
  return (
    <div className={styles.bar}>
      <button type="button" disabled={!model.previous || model.blocked} onClick={() => model.open(model.previous)}>
        <kbd>P</kbd> 前の球
      </button>
      <button type="button" disabled={!model.next || model.blocked} onClick={() => model.open(model.next)}>
        <kbd>N</kbd> 次の球
      </button>
      <h2>{about.filter(Boolean).join(" ")}</h2>
      <span className={ui.sub}>{ball.id}</span>
      {!model.failure && (
        <span role="status" className={styles.saving}>
          {SAVING[model.saving]}
        </span>
      )}
    </div>
  );
}

interface StageProps {
  model: ScreenModel;
  data: Dashboard | null;
  ball: Ball;
  sheet: Sheet;
  pitch: SheetPitch;
  clipView: ClipView;
  /** コースと姿勢が無いときの理由 */
  lack: string | null;
}

/** 1球分の映像、入力、コース、姿勢。球を変えるときは key で作り直す。 */
function Stage({ model, data, ball, sheet, pitch, clipView, lack }: StageProps) {
  const video = useRef<HTMLVideoElement>(null);
  const release = model.input.release ?? pitch.release;
  const clip = useClip(video, pitch, sheet.fps, release, clipView);
  const view = useBallView(data, ball, model.mates);
  return (
    <>
      <div className={ui.stack}>
        <Title model={model} ball={ball} />
        <Viewer
          game={ball.video}
          pitch={pitch}
          fps={sheet.fps}
          video={video}
          clip={clip}
          view={clipView}
          release={release}
        />
        <InputPanel model={model} sheet={sheet}>
          <Release clip={clip} input={model.input} release={release} onRelease={model.setRelease} />
        </InputPanel>
      </div>
      <div className={`${ui.stack} ${styles.side}`}>
        {lack ? (
          <p className={ui.card}>{lack}</p>
        ) : (
          <>
            <Course view={view} ball={ball} onPick={model.pick} />
            <Pose view={view} video={video} clip={clip} />
            <Facts view={view} />
          </>
        )}
      </div>
    </>
  );
}

export function GameScreen({ gameId, pitchId }: { gameId: string; pitchId: string | null }) {
  const model = useGameScreen(gameId, pitchId);
  const analysis = useDashboardData();
  const clipView = useClipView();
  const { match, ball, sheet, pitch } = model;

  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "n") model.open(model.next);
      else if (e.key === "p") model.open(model.previous);
      else if (e.key === "0") model.setPitch(false);
      else {
        const outcome = sheet?.outcomes[Number(e.key) - 1];
        if (outcome) model.setOutcome(outcome.key);
      }
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  const known = analysis.data?.games.some((g) => g.id === ball?.video) ?? false;
  const lack = known
    ? null
    : analysis.phase === "failed"
      ? `コースと姿勢を出せませんでした。${analysis.error}`
      : analysis.phase === "ready"
        ? "コースと姿勢は、「設定」でこの映像の投手を決めると出ます。"
        : "コースと姿勢を計算しています…";

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1>{match?.name ?? gameId}</h1>
        {match && <span className={ui.sub}>{[match.playedOn, match.venue].filter(Boolean).join(" ")}</span>}
        {known && analysis.phase === "building" && (
          <span role="status" className={ui.sub}>
            コースと姿勢を新しくしています…
          </span>
        )}
        {known && analysis.phase === "failed" && (
          <span role="alert">コースと姿勢を新しくできず、前の結果を出しています。{analysis.error}</span>
        )}
        {analysis.phase === "failed" && (
          <button type="button" onClick={analysis.retry}>
            もう一度計算する
          </button>
        )}
      </header>
      {model.error && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>{model.error}</p>
          <button type="button" onClick={model.reload}>
            もう一度読み込む
          </button>
        </div>
      )}
      {!match && !model.error && <p role="status">読み込んでいます…</p>}
      {model.failure && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>
            <strong>保存できていません。</strong> {model.failure}
          </p>
          <button type="button" onClick={model.retry}>
            もう一度保存する
          </button>{" "}
          <button type="button" onClick={model.reload}>
            直しを捨てて読み直す
          </button>
        </div>
      )}
      {match && (
        <div className={styles.columns}>
          <PitchList model={model} />
          {ball && sheet && pitch ? (
            <Stage
              key={ball.key}
              model={model}
              data={analysis.data}
              ball={ball}
              sheet={sheet}
              pitch={pitch}
              clipView={clipView}
              lack={lack}
            />
          ) : (
            <p>まだ見られる球がありません。</p>
          )}
        </div>
      )}
    </div>
  );
}
