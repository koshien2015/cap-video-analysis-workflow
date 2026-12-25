import { useState } from "react";

import type { MatchSheet } from "../../../../../shared/at-bats";
import ui from "../../ui/ui.module.css";
import { CHECK, fixesOf, guess, isSettled, linkOf } from "./at-bats";
import styles from "./index.module.css";
import { isAside, type Ball } from "./list";
import type { ScreenModel } from "./useGameScreen";

/** 打者を選んで、この球から打席を始める。候補が変わったら key で作り直す。 */
function Begin({ model, match, ball }: { model: ScreenModel; match: MatchSheet; ball: Ball }) {
  const { video, id } = ball;
  const link = linkOf(match, video, id);
  const fixed = fixesOf(match, video).find((f) => f.pitch === id);
  const [order, setOrder] = useState(() => fixed?.order ?? guess(match, video, id));
  return (
    <div className={styles.tools}>
      {link && (
        <label>
          打者{" "}
          <select value={order ?? ""} onChange={(e) => setOrder(Number(e.target.value))}>
            {link.atBats.map((a) => (
              <option key={a.order} value={a.order}>
                {a.inning}回 {a.batter} {a.result}
              </option>
            ))}
          </select>
        </label>
      )}
      <button type="button" disabled={model.busy} onClick={() => model.atBats.begin(video, id, link ? order : null)}>
        この球から打席を始める
      </button>
      {fixed && (
        <button type="button" disabled={model.busy} onClick={() => model.atBats.release(video, id)}>
          自動に戻す
        </button>
      )}
    </div>
  );
}

/** 区切りが違うときだけ使うので、要確認の打席でなければ畳んでおく。 */
export function AtBatFix({ model, match, ball }: { model: ScreenModel; match: MatchSheet; ball: Ball }) {
  const { row } = model;
  if (isAside(ball) || ball.state === "未確認") return null;
  const check = row?.status === CHECK;
  const fixes = fixesOf(match, ball.video);
  const fixed = fixes.find((f) => f.pitch === ball.id);
  return (
    <details open={check}>
      <summary>
        打席の区切り{" "}
        {check ? (
          <span className={styles.check}>要確認</span>
        ) : (
          <span className={ui.sub}>{row ? row.status : "どの打席か決まらない球"}</span>
        )}
        {fixed && <span className={ui.sub}> この球から始まると決めた</span>}
      </summary>
      {check && row.note && <p className={styles.note}>{row.note}</p>}
      {check && isSettled(row, model.balls) && (
        <div className={styles.tools}>
          <button type="button" disabled={model.busy} onClick={() => model.atBats.agree(row)}>
            この区切りで合っている
          </button>
        </div>
      )}
      <Begin
        key={`${match.videos.map((v) => v.revision).join()} ${row?.seq}`}
        model={model}
        match={match}
        ball={ball}
      />
      <p className={ui.sub}>
        区切りが違うときは、次の打席の最初の球を選んで「この球から打席を始める」を押す。決めた所は固定し、残りを自動で割り当て直す。
        {fixes.length > 0 && (
          <>
            {" "}
            <button type="button" disabled={model.busy} onClick={() => model.atBats.clear(ball.video)}>
              この映像の直しを全部、自動に戻す（{fixes.length}）
            </button>
          </>
        )}
      </p>
    </details>
  );
}
