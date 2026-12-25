import styles from "./App.module.css";
import { Analysis } from "./components/features/Analysis";
import { GameList } from "./components/features/GameList";
import { useRoute, type Route } from "./useRoute";

const PAGES: { route: Route; href: string; label: string }[] = [
  { route: "games", href: "#/", label: "試合" },
  { route: "analysis", href: "#/analysis", label: "全試合の分析" },
];

export function App() {
  const route = useRoute();
  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <span className={styles.name}>キャップ野球 分析</span>
        <nav className={styles.nav} aria-label="画面">
          {PAGES.map((p) => (
            <a key={p.route} href={p.href} aria-current={p.route === route ? "page" : undefined}>
              {p.label}
            </a>
          ))}
        </nav>
      </header>
      <main className={styles.main}>{route === "analysis" ? <Analysis /> : <GameList />}</main>
    </div>
  );
}
