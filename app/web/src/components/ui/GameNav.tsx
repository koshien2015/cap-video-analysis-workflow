import { atBatsHref, capsHref, gameHref, inputHref, setupHref, type Route } from "../../useRoute";
import styles from "./GameNav.module.css";

const TABS = [
  { page: "setup", label: "設定", href: setupHref },
  { page: "inputs", label: "投球", href: inputHref },
  { page: "atBats", label: "打席", href: atBatsHref },
  { page: "caps", label: "キャップ", href: capsHref },
  { page: "game", label: "分析", href: gameHref },
] as const;

/** 1試合の中の画面を行き来する。並びは、進める順。 */
export function GameNav({ game, page }: { game: string; page: Route["page"] }) {
  return (
    <nav className={styles.nav} aria-label={`${game} の画面`}>
      {TABS.map((tab) => (
        <a key={tab.page} href={tab.href(game)} aria-current={tab.page === page ? "page" : undefined}>
          {tab.label}
        </a>
      ))}
    </nav>
  );
}
