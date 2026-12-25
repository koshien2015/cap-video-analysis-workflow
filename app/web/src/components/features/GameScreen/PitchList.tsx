import { useEffect, useRef } from "react";

import type { MatchRow } from "../../../../../shared/at-bats";
import { HALVES } from "../../../lib/pitches";
import { setupHref } from "../../../useRoute";
import ui from "../../ui/ui.module.css";
import { CHECK } from "./at-bats";
import styles from "./index.module.css";
import { isAside, isLeft, type Ball, type Block, type VideoList } from "./list";
import { Pitchers } from "./Pitchers";
import { Scorebook } from "./Scorebook";
import type { ScreenModel } from "./useGameScreen";

const SIGNS: Record<Ball["state"], string> = {
  未確認: "?",
  結果なし: "…",
  入力済み: "",
  投球練習: "練",
  投球ではない: "−",
};

export const inningOf = (row: MatchRow) => (row.inning ? `${row.inning}回${row.half ? HALVES[row.half] : ""}` : "");
export const batterOf = (row: MatchRow) => row.batter ?? `${row.seq}人目`;

function BallButton({ ball, model }: { ball: Ball; model: ScreenModel }) {
  const now = ball.key === model.ball?.key;
  const own = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (now) own.current?.scrollIntoView?.({ block: "nearest" });
  }, [now]);
  const lacks = model.fixing && ball.video === model.ball?.video && model.caps.left.includes(ball.id);
  const about = [ball.place ? `${ball.place}球目` : "", ball.type, ball.outcome].filter(Boolean).join(" ");
  return (
    <button
      ref={own}
      type="button"
      className={ball.place ? styles.pitch : styles.chip}
      data-state={ball.state}
      aria-current={now ? "true" : undefined}
      aria-label={`${ball.number} ${about ? `${about} ` : ""}${ball.state}${lacks ? " 軌道まだ" : ""}`}
      disabled={model.blocked}
      onClick={() => model.open(ball)}
    >
      {ball.place ? (
        <>
          <span
            className={styles.count}
            title={ball.count ? "投げる前のボールとストライク" : "球の抜けがありそうで、カウントを決められない"}
          >
            {ball.count ? ball.count.join("-") : "?"}
          </span>
          <span>{ball.type || "球種 —"}</span>
          <span className={styles.outcome}>{ball.outcome || "結果 —"}</span>
        </>
      ) : (
        ball.number
      )}
      <span aria-hidden="true">
        {SIGNS[ball.state]}
        {lacks && "◌"}
      </span>
    </button>
  );
}

function BlockItem({ block, model }: { block: Block; model: ScreenModel }) {
  const { row, balls } = block;
  if (!row) {
    const open = balls.filter((b) => b.state === "未確認").length;
    return (
      <li className={styles.rest}>
        <span className={ui.sub}>{open ? `未確認 ${open}区間` : "打席に入っていない球"}</span>
        <div className={styles.chips}>
          {balls.map((b) => (
            <BallButton key={b.key} ball={b} model={model} />
          ))}
        </div>
      </li>
    );
  }
  const now = balls.some((b) => b.key === model.ball?.key);
  const left = balls.filter(isLeft).length;
  const inside = balls.filter((b) => b.place !== null).length;
  return (
    <li>
      <button
        type="button"
        className={styles.atBat}
        aria-expanded={now}
        disabled={model.blocked}
        onClick={() => !now && model.open(balls.find((b) => b.place !== null) ?? balls[0])}
      >
        <span>
          <strong>{batterOf(row)}</strong> {row.result || (left ? "" : "結果なし")}
          {block.continued && "（続き）"}
        </span>
        <span className={ui.sub}>
          {[inningOf(row), `${inside}球`, left > 0 && `残り ${left}`].filter(Boolean).join(" ")}
          {row.status === CHECK && <span className={styles.check}> 要確認</span>}
        </span>
      </button>
      {now && (
        <div className={styles.pitches}>
          {balls.map((b) => (
            <BallButton key={b.key} ball={b} model={model} />
          ))}
        </div>
      )}
    </li>
  );
}

interface VideoProps {
  video: VideoList;
  model: ScreenModel;
  onPitchers: () => void;
}

function Video({ video, model, onPitchers }: VideoProps) {
  const own = model.match?.videos.find((v) => v.id === video.id);
  const pitches = model.balls.filter((b) => b.video === video.id && !isAside(b)).map((b) => b.id);
  const broken = model.broken[video.id];
  return (
    <section aria-label={`映像${video.number}`}>
      <h3 className={styles.video}>
        映像{video.number} <span className={ui.sub}>{video.id}</span>
      </h3>
      {broken && <p role="alert">読めません。{broken}</p>}
      {!video.analyzed && (
        <p>
          まだ解析していません。<a href={setupHref(video.id)}>範囲を決めて解析する</a>
        </p>
      )}
      {video.analyzed && !broken && !video.blocks.length && <p className={ui.sub}>見せる球がありません。</p>}
      {video.analyzed && !broken && own && model.match && (
        <>
          <Pitchers video={video.id} onSaved={onPitchers} />
          <Scorebook match={model.match} video={own} pitches={pitches} model={model} />
        </>
      )}
      <ol className={styles.blocks}>
        {video.blocks.map((block) => (
          <BlockItem key={block.key} block={block} model={model} />
        ))}
      </ol>
    </section>
  );
}

/** スコアブックにはあるが、撮っていない打席 */
function Missing({ rows }: { rows: MatchRow[] }) {
  if (!rows.length) return null;
  return (
    <details className={styles.tool}>
      <summary>映像に球が無い打席 {rows.length}</summary>
      <ul>
        {rows.map((r) => (
          <li key={r.seq}>{[inningOf(r), batterOf(r), r.result].filter(Boolean).join(" ")}</li>
        ))}
      </ul>
    </details>
  );
}

export function PitchList({ model, onPitchers }: { model: ScreenModel; onPitchers: () => void }) {
  const { nextDoubt } = model;
  return (
    <nav className={`${ui.card} ${styles.list}`} aria-label="打席と球">
      <div className={styles.listHead}>
        <span>
          {model.match?.rows.length ?? 0}打席
          <span className={ui.sub}>{model.counting ? " 数え直しています…" : ""}</span>
        </span>
        {model.left > 0 ? (
          <button type="button" disabled={!model.nextLeft || model.blocked} onClick={() => model.open(model.nextLeft)}>
            次の残りへ（{model.left}）
          </button>
        ) : (
          <span>入力済み ✓</span>
        )}
        {model.doubts > 0 && (
          <button
            type="button"
            className={styles.check}
            disabled={!nextDoubt || model.blocked}
            onClick={() => model.open(nextDoubt)}
          >
            次の要確認へ（{model.doubts}）
          </button>
        )}
        {model.atBats.canUndo && (
          <button type="button" disabled={model.busy} onClick={() => void model.atBats.undo()}>
            打席の直しを元に戻す
          </button>
        )}
        <label className={ui.sub}>
          <input type="checkbox" checked={model.all} onChange={(e) => model.setAll(e.target.checked)} />{" "}
          投球ではない区間と練習も出す（{model.aside}）
        </label>
      </div>
      {model.stale && <p role="alert">打席を数え直せませんでした。{model.stale}</p>}
      {model.list.map((video) => (
        <Video key={video.id} video={video} model={model} onPitchers={onPitchers} />
      ))}
      <Missing rows={model.match?.rows.filter((r) => !r.pitches.length) ?? []} />
    </nav>
  );
}
