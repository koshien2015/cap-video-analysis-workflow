import type { GameVideo, Point, Values } from "../../../../../shared/setup";
import { tall } from "../../../lib/tall";
import ui from "../../ui/ui.module.css";
import styles from "./index.module.css";
import { isSet, numbersOf, SHAPES, type Shape } from "./shapes";
import { usePositions } from "./usePositions";

/** 拡大の窓に写す広さ（元の画素） */
const LENS = 48;

const clock = (sec: number) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;

function Drawn({ shape, values, size, on }: { shape: Shape; values: Values; size: [number, number]; on: boolean }) {
  const [width, height] = size;
  const stroke = { stroke: shape.color, strokeWidth: on ? 3 : 1.5, vectorEffect: "non-scaling-stroke" as const };
  if (shape.kind === "rect") {
    const rect = values[shape.key];
    if (!rect) return null;
    const [x, y, w, h] = rect;
    return (
      <rect
        x={x * width}
        y={y * height}
        width={w * width}
        height={h * height}
        fill={on ? shape.color : "none"}
        fillOpacity={0.12}
        {...stroke}
      />
    );
  }
  const ends = values[shape.key].map(([x, y]) => [x * width, y * height] as const);
  const [a, b] = ends;
  return (
    <>
      {a && b && <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} {...stroke} />}
      {ends.map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={Math.max(width, height) / 240} fill="none" {...stroke} />
      ))}
    </>
  );
}

function Lens({ at, src, size }: { at: Point; src: string; size: [number, number] }) {
  const [x, y] = [at[0] * size[0], at[1] * size[1]];
  return (
    <figure className={styles.lens}>
      <svg viewBox={`${x - LENS / 2} ${y - LENS / 2} ${LENS} ${LENS}`} aria-hidden="true">
        <image href={src} width={size[0]} height={size[1]} />
        <path d={`M${x - LENS} ${y}h${LENS * 2}M${x} ${y - LENS}v${LENS * 2}`} />
      </svg>
      <figcaption>
        拡大 横 {Math.round(x)}、縦 {Math.round(y)}
      </figcaption>
    </figure>
  );
}

interface Props {
  gameId: string;
  video: GameVideo;
  values: Values;
  onChange: (patch: Partial<Values>) => void;
}

export function Positions({ gameId, video, values, onChange }: Props) {
  const model = usePositions(gameId, video, values, onChange);
  const { shape, size, sec } = model;
  return (
    <section className={ui.card}>
      <h2>位置</h2>
      <div className={styles.tools} role="group" aria-label="決めるもの">
        {SHAPES.map((s) => (
          <button key={s.key} type="button" aria-pressed={s.key === shape.key} onClick={() => model.choose(s.key)}>
            <span className={styles.swatch} style={{ background: s.color }} />
            {s.label} {isSet(values, s) ? "✓" : "（まだ）"}
          </button>
        ))}
      </div>
      <p>
        {shape.help}。
        {shape.kind === "rect" ? "左上から右下へドラッグする。" : "押したまま動かすと、細かく合わせられる。"}
      </p>
      <div className={styles.stage}>
        <div className={styles.screen} {...tall(size)}>
          <img
            src={model.src}
            alt={`${clock(sec)} の画面`}
            width={size[0]}
            height={size[1]}
            onLoad={() => model.setImage("ready")}
            onError={() => model.setImage("failed")}
          />
          <svg
            viewBox={`0 0 ${size[0]} ${size[1]}`}
            data-testid="stage"
            onPointerDown={model.down}
            onPointerMove={model.move}
            onPointerUp={model.up}
            onPointerCancel={model.up}
          >
            {SHAPES.map((s) => (
              <Drawn key={s.key} shape={s} values={values} size={size} on={s.key === shape.key} />
            ))}
          </svg>
          {model.image === "loading" && (
            <p role="status" className={styles.wait}>
              画像を取り出しています…
            </p>
          )}
          {model.image === "failed" && (
            <p role="alert" className={styles.wait}>
              この時刻の画像を取り出せませんでした
            </p>
          )}
        </div>
        <div className={styles.side}>
          {shape.kind === "ends" && model.focus && <Lens at={model.focus} src={model.src} size={size} />}
          <div className={styles.numbers}>
            {numbersOf(values, shape, size).map((n, i) => (
              <label key={n.name} className={ui.field}>
                {n.name}
                <input
                  type="number"
                  step={n.step}
                  value={n.value ?? ""}
                  disabled={n.value === null}
                  onChange={(e) => model.setNumber(i, e.target.valueAsNumber)}
                />
              </label>
            ))}
          </div>
          <button type="button" onClick={model.clear}>
            {shape.label}を消す
          </button>
        </div>
      </div>
      <div className={ui.row}>
        <label className={styles.time}>
          <span>時刻 {clock(sec)}</span>
          <input
            type="range"
            min={0}
            max={Math.floor(video.durationSec)}
            value={sec}
            aria-valuetext={clock(sec)}
            onChange={(e) => model.seek(e.target.valueAsNumber)}
          />
        </label>
        {[-10, -1, 1, 10].map((step) => (
          <button key={step} type="button" onClick={() => model.seek(sec + step)}>
            {step > 0 ? `+${step}` : `−${-step}`}秒
          </button>
        ))}
      </div>
    </section>
  );
}
