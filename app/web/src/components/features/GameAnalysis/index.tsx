import type { Dashboard } from "../../../../../shared/analysis";
import { gameHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import { GameView } from "./GameView";
import styles from "./index.module.css";
import { PitchView } from "./PitchView";
import { useGameAnalysis } from "./useGameAnalysis";

interface Props {
  data: Dashboard;
  gameId: string;
  pitchId: string | null;
}

export function GameAnalysis({ data, gameId, pitchId }: Props) {
  const model = useGameAnalysis(data, gameId, pitchId);
  const { pitch } = model;
  if (!model.all.length) {
    return (
      <div className={ui.page}>
        <p>
          {gameId} の分析はまだありません。投手の名前（config.json の pitchers）と、投球の結果を入力すると出ます。
          <a href="#/">試合の一覧へ</a>
        </p>
      </div>
    );
  }
  return (
    <div className={ui.page}>
      <div className={styles.head}>
        <nav aria-label="見ている場所">
          <ol className={styles.crumbs}>
            <li>{pitch ? <a href={gameHref(gameId)}>{gameId}</a> : <h1>{gameId}</h1>}</li>
            {pitch && (
              <li>
                <h1>{model.number}球目</h1>
              </li>
            )}
          </ol>
        </nav>
        {pitch && (
          <div className={styles.steps}>
            {model.previous && <a href={gameHref(gameId, model.previous.id)}>← 前の球</a>}
            <span className={ui.sub}>{model.place}</span>
            {model.next && <a href={gameHref(gameId, model.next.id)}>次の球 →</a>}
          </div>
        )}
      </div>
      {pitchId && !pitch && <p role="alert">{pitchId} は、この試合の分析にありません。</p>}
      {pitch ? <PitchView key={pitch.key} data={data} pitch={pitch} types={model.types} /> : <GameView model={model} />}
    </div>
  );
}
