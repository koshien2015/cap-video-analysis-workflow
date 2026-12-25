import styles from "./App.module.css";
import { DashboardData } from "./components/features/DashboardData";
import { GameAnalysis } from "./components/features/GameAnalysis";
import { GameList } from "./components/features/GameList";
import { GameSetup } from "./components/features/GameSetup";
import { PitchInputs } from "./components/features/PitchInputs";
import { RegisterVideo } from "./components/features/RegisterVideo";
import { Trends } from "./components/features/Trends";
import { useRoute } from "./useRoute";

export function App() {
  const route = useRoute();
  const trends = route.page === "trends";
  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <span className={styles.name}>キャップ野球 分析</span>
        <nav className={styles.nav} aria-label="画面">
          <a href="#/" aria-current={trends ? undefined : route.page === "games" ? "page" : "true"}>
            試合
          </a>
          <a href="#/trends" aria-current={trends ? "page" : undefined}>
            全試合の傾向
          </a>
        </nav>
      </header>
      <main className={styles.main}>
        {route.page === "games" ? (
          <GameList />
        ) : route.page === "register" ? (
          <RegisterVideo />
        ) : route.page === "setup" ? (
          <GameSetup key={route.game} gameId={route.game} />
        ) : route.page === "inputs" ? (
          <PitchInputs key={route.game} gameId={route.game} pitchId={route.pitch} />
        ) : (
          <DashboardData>
            {(data) =>
              route.page === "game" ? (
                <GameAnalysis
                  key={route.game}
                  data={data}
                  gameId={route.game}
                  pitchId={route.pitch}
                  atBatSeq={route.atBat}
                />
              ) : (
                <Trends data={data} />
              )
            }
          </DashboardData>
        )}
      </main>
    </div>
  );
}
