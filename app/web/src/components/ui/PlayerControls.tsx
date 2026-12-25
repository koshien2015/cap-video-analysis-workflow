import styles from "./Pose.module.css";
import type { Player } from "./usePlayer";

const STEP = 1 / 30;

const timeLabel = (t: number) => (Math.abs(t) < 0.005 ? "リリース" : `${t < 0 ? "−" : "+"}${Math.abs(t).toFixed(2)}秒`);

export function PlayerControls({ player, from, to }: { player: Player; from: number; to: number }) {
  return (
    <div className={styles.controls}>
      <button type="button" onClick={player.toggle}>
        {player.playing ? "止める" : "再生"}
      </button>
      <button type="button" onClick={() => player.seek(0)}>
        リリース
      </button>
      <input
        type="range"
        min={from}
        max={to}
        step={STEP}
        value={player.t}
        aria-label="リリースからの秒"
        aria-valuetext={timeLabel(player.t)}
        onChange={(e) => player.seek(Number(e.target.value))}
      />
      <output>{timeLabel(player.t)}</output>
    </div>
  );
}
