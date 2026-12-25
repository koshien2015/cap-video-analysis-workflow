import type { Dashboard } from "../../../../../shared/analysis";
import { gameHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import { GameView } from "./GameView";
import { useGameSummary } from "./useGameSummary";

/** 1試合の全部の映像をまとめた集計。1球や1打席は、試合の画面で見る。 */
export function GameSummary({ data, gameId }: { data: Dashboard; gameId: string }) {
  const model = useGameSummary(data, gameId);
  return (
    <div className={ui.page}>
      {model.all.length ? (
        <>
          <h1>{model.match}</h1>
          <GameView model={model} />
        </>
      ) : (
        <p>
          {gameId} の集計はまだありません。<a href={gameHref(gameId)}>試合の画面</a>
          で投手を決め、投球の結果を入力すると出ます。
        </p>
      )}
    </div>
  );
}
