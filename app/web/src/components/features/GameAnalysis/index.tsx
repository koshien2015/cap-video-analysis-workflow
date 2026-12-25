import type { Dashboard } from "../../../../../shared/analysis";
import { atBatHref, gameHref, inputHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import { AtBatView } from "./AtBatView";
import { GameView } from "./GameView";
import styles from "./index.module.css";
import { PitchView } from "./PitchView";
import { useGameAnalysis } from "./useGameAnalysis";

interface Props {
  data: Dashboard;
  gameId: string;
  pitchId: string | null;
  atBatSeq: number | null;
}

export function GameAnalysis({ data, gameId, pitchId, atBatSeq }: Props) {
  const model = useGameAnalysis(data, gameId, pitchId, atBatSeq);
  const { pitch, atBat, steps } = model;
  if (!model.all.length) {
    return (
      <div className={ui.page}>
        <p>
          {gameId} の分析はまだありません。投手の名前（config.json の pitchers）を書き、
          <a href={inputHref(gameId)}>投球の結果を入力する</a>と出ます。
          <a href="#/">試合の一覧へ</a>
        </p>
      </div>
    );
  }
  const inside = pitch ?? atBat;
  return (
    <div className={ui.page}>
      <div className={styles.head}>
        <nav aria-label="見ている場所">
          <ol className={styles.crumbs}>
            <li>{inside ? <a href={gameHref(gameId)}>{gameId}</a> : <h1>{gameId}</h1>}</li>
            {atBat && (
              <li>
                {pitch ? (
                  <a href={atBatHref(gameId, atBat.seq)}>
                    {atBat.seq}打席目 {atBat.title}
                  </a>
                ) : (
                  <h1>
                    {atBat.seq}打席目 {atBat.title}
                  </h1>
                )}
              </li>
            )}
            {pitch && (
              <li>
                <h1>{model.number}球目</h1>
              </li>
            )}
          </ol>
        </nav>
        {!inside && <a href={inputHref(gameId)}>投球の確認と入力</a>}
        {inside && (
          <div className={styles.steps}>
            {steps.previous && <a href={steps.previous}>← 前の{steps.unit}</a>}
            <span className={ui.sub}>{steps.place}</span>
            {steps.next && <a href={steps.next}>次の{steps.unit} →</a>}
          </div>
        )}
      </div>
      {(pitchId !== null || atBatSeq !== null) && !inside && (
        <p role="alert">{pitchId ?? `${atBatSeq}打席目`} は、この試合の分析にありません。</p>
      )}
      {pitch ? (
        <PitchView key={pitch.key} data={data} pitch={pitch} types={model.types} />
      ) : atBat ? (
        <AtBatView key={atBat.key} data={data} atBat={atBat} types={model.types} />
      ) : (
        <GameView model={model} />
      )}
    </div>
  );
}
