import type { RefObject } from "react";

import { FlightViewer } from "../../ui/FlightViewer";
import { Mark } from "../../ui/Mark";
import { PoseStage } from "../../ui/PoseStage";
import ui from "../../ui/ui.module.css";
import { useShownSec } from "../../ui/useFilm";
import { ZoneChart } from "../../ui/ZoneChart";
import zone from "../../ui/ZonePanel.module.css";
import styles from "./index.module.css";
import type { Ball } from "./list";
import type { BallView } from "./useBallView";
import type { ClipModel } from "./useClip";

interface CourseProps {
  view: BallView;
  ball: Ball;
  video: RefObject<HTMLVideoElement | null>;
  clip: ClipModel;
  onPick: (key: string) => void;
}

/** 映像の時刻に合わせてキャップを動かす。コマごとに描き直すので、コースの図とは分けておく。 */
function Flying({ view, ball, video, clip }: Omit<CourseProps, "onPick">) {
  const shown = useShownSec(video);
  const sec = clip.missing ? clip.manual : shown;
  const t = sec === null || view.clipSec === null ? undefined : sec - view.clipSec;
  return <FlightViewer flights={view.flights} selected={ball.key} zone={view.zone} t={t} />;
}

export function Course({ view, ball, video, clip, onPick }: CourseProps) {
  const style = view.points.find((p) => p.key === ball.key)?.style;
  return (
    <section className={zone.panel} aria-label="コース">
      <div className={zone.head}>
        <strong>
          {style && <Mark style={style} />} {ball.type || "球種未入力"}
        </strong>
        <div className={zone.switch} role="group" aria-label="図に出すもの">
          <button type="button" aria-pressed={!view.trails} onClick={() => view.setTrails(false)}>
            順番
          </button>
          <button type="button" aria-pressed={view.trails} onClick={() => view.setTrails(true)}>
            全球の軌道
          </button>
        </div>
      </div>
      <ZoneChart
        points={view.points}
        zone={view.zone}
        curves={view.curves}
        links={view.links}
        selected={ball.key}
        label="投手側から見たコースと軌道（推定）"
        hint={view.found?.course ? "投手側から見た推定。番号は投げた順" : "この球のコースは読めていません"}
        onPick={onPick}
      />
      {view.flights.length > 0 && <Flying view={view} ball={ball} video={video} clip={clip} />}
    </section>
  );
}

interface PoseProps {
  view: BallView;
  video: RefObject<HTMLVideoElement | null>;
  clip: ClipModel;
}

/** 映像と同じ時刻の姿勢。コマごとに描き直すので、ほかと分けておく。 */
function Moving({ view, video, clip, clipSec }: PoseProps & { clipSec: number }) {
  const shown = useShownSec(video);
  const sec = clip.missing ? clip.manual : (shown ?? clipSec);
  // 骨格があるのはリリースの前後だけなので、その外では端の姿勢で止める
  const times = view.layers.at(-1)?.frames.map(([t]) => t) ?? [];
  const t = Math.min(times.at(-1) ?? 0, Math.max(times[0] ?? 0, sec - clipSec));
  return <PoseStage layers={view.layers} t={t} cap={view.cap} label="投手の骨格。選んだ球を濃くする" />;
}

export function Pose(props: PoseProps) {
  const { clipSec, layers } = props.view;
  return (
    <section className={ui.card} aria-label="姿勢">
      <h2>
        姿勢{" "}
        <span className={ui.sub}>
          {layers.length > 1 ? "映像と一緒に動く。薄いのは同じ打席の球" : "映像と一緒に動く"}
        </span>
      </h2>
      {clipSec === null ? (
        <p className={ui.sub}>この球の骨格はまだありません。</p>
      ) : (
        <Moving {...props} clipSec={clipSec} />
      )}
    </section>
  );
}

export function Facts({ view }: { view: BallView }) {
  if (!view.facts.length) return null;
  return (
    <details className={ui.card}>
      <summary>この球の数値（推定）</summary>
      <dl className={styles.facts}>
        {view.facts.map((f) => (
          <div key={f.label} style={{ display: "contents" }}>
            <dt title={f.help || undefined}>{f.label}</dt>
            <dd>{f.value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
