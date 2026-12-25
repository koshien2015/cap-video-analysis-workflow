import { atBatsHref, capsHref, gameHref, setupHref, summaryHref, type GamePage } from "../../useRoute";
import styles from "./GameNav.module.css";

const TABS = [
  { page: "game", label: "試合", href: gameHref },
  { page: "summary", label: "全体の集計", href: summaryHref },
  { page: "atBats", label: "打席の直し", href: atBatsHref },
  { page: "caps", label: "キャップの直し", href: capsHref },
  { page: "setup", label: "設定", href: setupHref },
] as const;

/** 1試合の中の画面を行き来する。選んだ球は、どの画面へも持っていく。 */
export function GameNav({ game, pitch, page }: { game: string; pitch: string | null; page: GamePage }) {
  return (
    <nav className={styles.nav} aria-label={`${game} の画面`}>
      {TABS.map((tab) => (
        <a key={tab.page} href={tab.href(game, pitch)} aria-current={tab.page === page ? "page" : undefined}>
          {tab.label}
        </a>
      ))}
    </nav>
  );
}
