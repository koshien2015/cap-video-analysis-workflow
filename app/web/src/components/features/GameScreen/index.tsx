import { useEffect, useRef } from "react";

import type { Dashboard } from "../../../../../shared/analysis";
import type { Sheet, SheetPitch } from "../../../../../shared/inputs";
import ui from "../../ui/ui.module.css";
import { useDashboardData } from "../DashboardData/useDashboardData";
import { Course, Facts, Pose } from "./Analysis";
import { AtBatFix } from "./AtBatFix";
import { CapFix } from "./CapFix";
import { Catch, meanText } from "./Catch";
import styles from "./index.module.css";
import { InputPanel } from "./InputPanel";
import { isAside, type Ball } from "./list";
import { batterOf, inningOf, PitchList } from "./PitchList";
import { useBallView } from "./useBallView";
import { useClip, useClipView, type ClipView } from "./useClip";
import { useGameScreen, type ScreenModel } from "./useGameScreen";
import { isTyping, Release, Viewer } from "./Viewer";

const SAVING = { none: "選ぶたびに保存します", saving: "保存しています…", saved: "保存しました" };

function Title({ model, ball }: { model: ScreenModel; ball: Ball }) {
  const { row, fixing, caps } = model;
  const saving = fixing && caps.saving !== "none" ? caps.saving : model.saving;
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
      {!model.failure && !model.caps.failure && (
        <span role="status" className={styles.saving}>
          {model.busy ? "割り当て直しています…" : SAVING[saving]}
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
  /** 分析が今の入力に追い付いているか */
  phase: "checking" | "building" | "ready" | "failed";
}

/** 1球分の映像、入力、コース、姿勢。球を変えるときは key で作り直す。 */
function Stage({ model, data, ball, sheet, pitch, clipView, lack, phase }: StageProps) {
  const video = useRef<HTMLVideoElement>(null);
  const { release } = model;
  const clip = useClip(video, pitch, sheet.fps, release, clipView);
  const view = useBallView(data, ball, model.mates);
  return (
    <>
      <div className={ui.stack}>
        <Title model={model} ball={ball} />
        {model.fixing ? (
          <CapFix model={model} ball={ball} />
        ) : (
          <Viewer
            game={ball.video}
            pitch={pitch}
            fps={sheet.fps}
            video={video}
            clip={clip}
            view={clipView}
            release={release}
            onFix={model.toggleFixing}
            onCatch={() => model.setCaught(clip.now())}
          />
        )}
        <InputPanel
          model={model}
          sheet={sheet}
          mean={meanText(view.found?.meanSpeed ?? null, model.retiming(phase === "ready"), phase === "failed")}
        >
          {!model.fixing && !isAside(ball) && <Catch model={model} clip={clip} auto={pitch.caught} />}
          {model.match && <AtBatFix model={model} match={model.match} ball={ball} />}
          {!model.fixing && <Release clip={clip} input={model.input} release={release} onRelease={model.setRelease} />}
        </InputPanel>
      </div>
      <div className={`${ui.stack} ${styles.side}`}>
        {lack ? (
          <p className={ui.card}>{lack}</p>
        ) : (
          <>
            <Course view={view} ball={ball} onPick={model.pick} />
            <Pose key={String(model.fixing)} view={view} video={video} clip={clip} />
            <Facts view={view} />
          </>
        )}
      </div>
    </>
  );
}

interface Props {
  gameId: string;
  pitchId: string | null;
  /** 軌道の直しから始める */
  fixing?: boolean;
}

export function GameScreen({ gameId, pitchId, fixing = false }: Props) {
  const analysis = useDashboardData();
  const model = useGameScreen(gameId, pitchId, { fixing, onStale: analysis.retry });
  const clipView = useClipView();
  const { match, ball, sheet, pitch } = model;

  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "n") model.open(model.next);
      else if (e.key === "p") model.open(model.previous);
      else if (e.key === "t") model.toggleFixing();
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
        ? "コースと姿勢は、左の一覧の「投手」で、この映像の投手を決めると出ます。"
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
      {model.caps.failure && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>
            <strong>キャップの位置を保存できていません。</strong> {model.caps.failure}
          </p>
          <button type="button" onClick={model.caps.retry}>
            もう一度保存する
          </button>{" "}
          <button type="button" onClick={model.caps.reload}>
            直しを捨てて読み直す
          </button>
        </div>
      )}
      {model.atBats.failure && (
        <div role="alert" className={`${ui.card} ${ui.alert}`}>
          <p>
            <strong>打席を変えられませんでした。</strong> {model.atBats.failure}
          </p>
          <button type="button" onClick={model.reload}>
            読み直す
          </button>
        </div>
      )}
      {match && (
        <div className={styles.columns}>
          <PitchList model={model} onPitchers={analysis.retry} />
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
              phase={analysis.phase}
            />
          ) : (
            <p>まだ見られる球がありません。</p>
          )}
        </div>
      )}
    </div>
  );
}
