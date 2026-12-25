import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import Database from "better-sqlite3";
import request from "supertest";
import { afterEach, beforeEach, expect, test } from "vitest";

import { motionSchema } from "../shared/motion";
import { createApp } from "./app";
import { fakeEngine } from "./test-engine";

const PORT = 4310;
const HOST = `127.0.0.1:${PORT}`;
const SCHEMA = readFileSync(path.join(import.meta.dirname, "../shared/samples/inputs.sql"), "utf8");
let workspace: string;
let folder: string;
let reports: string;

const pose = (wrist: [number | null, number | null, number][]) =>
  JSON.stringify({
    meta: { fps: 29.97 },
    frames: wrist.map((q, i) => ({ frame_index: 100 + i, keypoints: { right_wrist: q, nose: [null, null, 0] } })),
  });
const db = (work: (db: Database.Database) => void) => {
  const open = new Database(path.join(workspace, "inputs.sqlite"));
  work(open);
  open.close();
};

beforeEach(() => {
  workspace = mkdtempSync(path.join(tmpdir(), "cap-motion-"));
  folder = path.join(workspace, "games", "g1", "pitches", "pitch-0001");
  reports = path.join(workspace, "games", "g1", "reports");
  mkdirSync(folder, { recursive: true });
  mkdirSync(reports);
  db((open) => open.exec(SCHEMA));
  writeFileSync(path.join(folder, "pitcher.pose.json"), pose([[10.04, 20, 0.9], [11, 21, 0.2], [12, 22, 0.3]])); // prettier-ignore
  writeFileSync(path.join(folder, "batter.pose.json"), pose([[null, null, 0], [50, 60, 1], [51, 61, 1]])); // prettier-ignore
});
afterEach(() => rmSync(workspace, { recursive: true, force: true }));

const get = (url: string) =>
  request(createApp({ engine: fakeEngine({}), workspace, web: workspace, port: PORT }))
    .get(url)
    .set("Host", HOST);
const motion = async (pitch = "pitch-0001") => {
  const reply = await get(`/api/games/g1/pitches/${pitch}/motion`);
  expect(reply.status).toBe(200);
  return motionSchema.parse(reply.body);
};

test("コマの順に骨格を返し、信頼度の低い点と写っていないコマは空にする", async () => {
  const found = await motion();
  expect([found.fps, found.start, found.burned]).toEqual([29.97, 100, false]);
  expect(found.pitcher.map((j) => j?.[10] ?? null)).toEqual([[10, 20], null, [12, 22]]);
  expect(found.pitcher[0]?.[0]).toBeNull();
  expect(found.batter.map((j) => j !== null)).toEqual([false, true, true]);
  expect([found.cap, found.capFrom]).toEqual([[], null]);
});

test("軌道は、人が読んだ位置があればそれだけを、無ければモデルの位置を使う", async () => {
  writeFileSync(
    path.join(reports, "cap-auto.csv"),
    "pitch_id,frame_index,x,y\r\npitch-0001,112,3,4\r\npitch-0001,110,1.5,2\r\npitch-0002,110,9,9\r\n",
  );
  expect(await motion()).toMatchObject({
    capFrom: "model",
    cap: [
      { frame: 110, x: 1.5, y: 2 },
      { frame: 112, x: 3, y: 4 },
    ],
  });
  db((open) => open.exec("INSERT INTO cap_points VALUES ('g1', 'pitch-0001', 111, 7, 8, 1)"));
  expect(await motion()).toMatchObject({ capFrom: "read", cap: [{ frame: 111, x: 7, y: 8 }] });
});

test("動画は骨格の無い方を渡し、前の版の動画しか無ければ、それと知らせて渡す", async () => {
  const url = "/workspace/games/g1/pitches/pitch-0001/clip.mp4";
  expect((await get(url)).status).toBe(404);
  writeFileSync(path.join(folder, "overlay.mp4"), "old");
  expect((await get(url)).body.toString()).toBe("old");
  expect((await motion()).burned).toBe(true);
  writeFileSync(path.join(folder, "clip.mp4"), "new");
  expect((await get(url)).body.toString()).toBe("new");
  expect((await motion()).burned).toBe(false);
});

test("無い球は404で返し、フォルダの外は見せない", async () => {
  expect((await get("/api/games/g1/pitches/pitch-0009/motion")).body).toEqual({ error: "この球の骨格がありません" });
  expect((await get("/api/games/g1/pitches/..%2Fpitch-0001/motion")).status).toBe(404);
  expect((await get("/api/games/..%2Fg1/pitches/pitch-0001/motion")).status).toBe(404);
});
