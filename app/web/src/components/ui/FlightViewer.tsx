import { useMemo, useRef, useState, type PointerEvent } from "react";

import type { Flight } from "../../../../shared/analysis";
import { placeAt } from "../../lib/course";
import { projector, turned, VIEWS, zoomed, type Point3, type View } from "../../lib/orbit";
import styles from "./FlightViewer.module.css";

interface Props {
  flights: { key: string; color: string; flight: Flight }[];
  selected: string;
  zone: [number, number] | null;
  /** リリースからの秒。その時刻の位置にキャップを出す */
  t?: number;
}

const [WIDTH, HEIGHT] = [400, 280];
/** 投手板からベースまで（標準）と、投手板の幅の半分、ホームベースの幅の半分と奥行き（m） */
const [RUBBER, HALF_RUBBER, HALF_PLATE, PLATE_DEPTH] = [-9.22, 0.305, 0.216, 0.432];
const [LEFT, RIGHT, BACK, FRONT] = [-2, 2, -10, 1];
const ZOOM = 1.25;
const [FIRST] = VIEWS;

const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => from + i);
const FLOOR: Point3[][] = [
  ...range(LEFT, RIGHT).map((x): Point3[] => [[x, BACK, 0], [x, FRONT, 0]]), // prettier-ignore
  ...range(BACK, FRONT).map((y): Point3[] => [[LEFT, y, 0], [RIGHT, y, 0]]), // prettier-ignore
];
const PLATE: Point3[] = [
  [-HALF_PLATE, 0, 0],
  [HALF_PLATE, 0, 0],
  [HALF_PLATE, PLATE_DEPTH / 2, 0],
  [0, PLATE_DEPTH, 0],
  [-HALF_PLATE, PLATE_DEPTH / 2, 0],
  [-HALF_PLATE, 0, 0],
];

/** ベースの上の箱。投手側の面を先頭に、奥の面、奥行きの4辺 */
function boxOf([low, high]: [number, number]): Point3[][] {
  const corners: [number, number][] = [[-HALF_PLATE, low], [HALF_PLATE, low], [HALF_PLATE, high], [-HALF_PLATE, high], [-HALF_PLATE, low]]; // prettier-ignore
  const face = (y: number) => corners.map(([x, z]): Point3 => [x, y, z]);
  return [
    face(0),
    face(PLATE_DEPTH),
    ...corners.slice(1).map(([x, z]): Point3[] => [[x, 0, z], [x, PLATE_DEPTH, z]]), // prettier-ignore
  ];
}

function noteOf(flight: Flight | undefined): string {
  if (!flight) return "この球の軌道は、読めた位置が足りないので出せません";
  const how = flight.timed
    ? "捕球のコマから求めた、この球の速さによる推定"
    : `${flight.arrival.toFixed(2)}秒でベースに届くとみなした目安`;
  return `${how}。${flight.release ? "点線は、手から見え始めまでをつないだだけの線" : "手元は見えていない"}`;
}

/** 回して見られる軌道。ドラッグで回し、ボタンで決まった視点へ移る。 */
export function FlightViewer({ flights, selected, zone, t }: Props) {
  const [view, setView] = useState<View>(() => (FIRST as (typeof VIEWS)[number]).view);
  const drag = useRef<[number, number] | null>(null);
  const draw = useMemo(() => projector(view, WIDTH, HEIGHT), [view]);
  const d = (points: Point3[]) =>
    draw
      .line(points)
      .map((piece) => `M${piece.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L")}`)
      .join("");

  const own = flights.find((f) => f.key === selected)?.flight;
  // 選んだ球は、ほかの球に隠れないように最後に描く
  const order = [...flights].sort((a, b) => Number(a.key === selected) - Number(b.key === selected));
  const now = own && t !== undefined ? placeAt(own.path, t) : null;
  const cap = now && draw.point(now);
  const shadow = now && draw.point([now[0], now[1], 0]);

  const move = (e: PointerEvent<SVGSVGElement>) => {
    if (!drag.current) return;
    const [x, y] = drag.current;
    drag.current = [e.clientX, e.clientY];
    setView((v) => turned(v, e.clientX - x, e.clientY - y));
  };
  const drop = () => {
    drag.current = null;
  };

  return (
    <div role="group" aria-label="3Dの軌道（推定）" className={styles.viewer}>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className={styles.scene}
        role="img"
        aria-label="軌道の3D。ドラッグで回す"
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          drag.current = [e.clientX, e.clientY];
          // 図の外まで動かしても回し続ける。試験の環境には無い
          if ("setPointerCapture" in e.currentTarget) e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={move}
        onPointerUp={drop}
        onPointerCancel={drop}
      >
        <path className={styles.floor} d={FLOOR.map(d).join("")} />
        <path
          className={styles.rubber}
          d={d([
            [-HALF_RUBBER, RUBBER, 0],
            [HALF_RUBBER, RUBBER, 0],
          ])}
        />{" "}
        {/* prettier-ignore */}
        <path className={styles.plate} d={d(PLATE)} />
        {order.map(({ key, flight }) => (
          <path
            key={key}
            className={key === selected ? styles.shadow : `${styles.shadow} ${styles.other}`}
            d={d(flight.path.map(([, x, y]) => [x, y, 0]))}
          />
        ))}
        {zone &&
          boxOf(zone).map((side, i) => (
            <path key={i} data-part="zone" className={i ? styles.edge : styles.zone} d={d(side)} />
          ))}
        {order.map(({ key, color, flight }) => {
          const start = flight.path[0];
          const faint = key === selected ? "" : styles.other;
          return (
            <g key={key} stroke={color} className={faint}>
              {flight.release && start && (
                <path
                  data-part="unseen"
                  data-key={key}
                  className={styles.unseen}
                  d={d([flight.release, [start[1], start[2], start[3]]])}
                />
              )}
              <path
                data-part="path"
                data-key={key}
                className={styles.path}
                d={d(flight.path.map(([, x, y, z]) => [x, y, z]))}
              />
            </g>
          );
        })}
        {shadow && (
          <ellipse data-part="cap-shadow" className={styles.capShadow} cx={shadow[0]} cy={shadow[1]} rx="4" ry="2" />
        )}
        {cap && <circle data-part="cap" className={styles.cap} cx={cap[0]} cy={cap[1]} r="4.5" />}
      </svg>
      <div className={styles.controls}>
        <div className={styles.views} role="group" aria-label="視点">
          {VIEWS.map((v) => (
            <button key={v.name} type="button" aria-pressed={view === v.view} onClick={() => setView(v.view)}>
              {v.name}
            </button>
          ))}
        </div>
        <div className={styles.views} role="group" aria-label="大きさ">
          <button type="button" aria-label="離す" onClick={() => setView((v) => zoomed(v, 1 / ZOOM))}>
            −
          </button>
          <button type="button" aria-label="近づける" onClick={() => setView((v) => zoomed(v, ZOOM))}>
            ＋
          </button>
        </div>
      </div>
      <p className={styles.note}>{noteOf(own)}</p>
    </div>
  );
}
