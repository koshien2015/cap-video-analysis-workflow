import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import Database from "better-sqlite3";
import request from "supertest";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { gamesSchema } from "../shared/contract";
import { EMPTY_INPUT, sheetSchema, type PitchInput } from "../shared/inputs";
import games from "../shared/samples/games.json";
import sample from "../shared/samples/pitches.json";
import { createApp } from "./app";
import { fakeEngine } from "./test-engine";

const PORT = 4310;
const HOST = `127.0.0.1:${PORT}`;
const SCHEMA = readFileSync(path.join(import.meta.dirname, "../shared/samples/inputs.sql"), "utf8");
const pitches = vi.fn(async () => sheetSchema.parse(sample));
let workspace: string;

function sql(text: string): unknown[] {
  const db = new Database(path.join(workspace, "inputs.sqlite"));
  try {
    const statement = db.prepare(text);
    return statement.reader ? statement.raw().all() : [statement.run()];
  } finally {
    db.close();
  }
}

beforeEach(() => {
  workspace = mkdtempSync(path.join(tmpdir(), "cap-inputs-"));
  const db = new Database(path.join(workspace, "inputs.sqlite"));
  db.exec(SCHEMA);
  db.close();
  pitches.mockClear();
});
afterEach(() => rmSync(workspace, { recursive: true, force: true }));

function start() {
  const engine = { games: async () => gamesSchema.parse(games), pitches };
  return createApp({ engine: fakeEngine(engine), workspace, web: workspace, port: PORT });
}
const read = (app: ReturnType<typeof start>, game = "g1") =>
  request(app).get(`/api/games/${game}/pitches`).set("Host", HOST);
const put = (app: ReturnType<typeof start>, body: object, pitch = "pitch-0001", origin = `http://${HOST}`) =>
  request(app).put(`/api/games/g1/pitches/${pitch}`).set("Host", HOST).set("Origin", origin).send(body);
const change = (after: Partial<PitchInput>, before: PitchInput = EMPTY_INPUT) => ({
  before,
  after: { ...before, ...after },
});

test("入力の材料と、今の入力を返す", async () => {
  sql("INSERT INTO pitch_results VALUES ('g1', 'pitch-0002', 'ball', 5, '低い')");
  sql("INSERT INTO pitch_results VALUES ('g2', 'pitch-0003', 'ball', 0, 'ほかの試合')");
  sql("INSERT INTO pitch_truth VALUES ('g1', 'pitch-0001', 0, '')");
  sql("INSERT INTO cap_points VALUES ('g1', 'pitch-0002', 50, 1, 1, 0)");
  sql("INSERT INTO cap_points VALUES ('g1', 'pitch-0002', 52, 1, 1, 1)");
  sql("INSERT INTO cap_points VALUES ('g1', 'pitch-0002', 51, 1, 1, 1)");
  sql("INSERT INTO cap_points VALUES ('g2', 'pitch-0003', 51, 1, 1, 1)");
  const { body } = await read(start());
  expect(body.pitches).toHaveLength(3);
  expect(body.bounces).toEqual({ "pitch-0002": 51 });
  expect(body.inputs).toEqual({
    "pitch-0001": { ...EMPTY_INPUT, isPitch: false },
    "pitch-0002": { ...EMPTY_INPUT, outcome: "ball", pitchType: 5, memo: "低い" },
  });
});

test("1球を保存し、消すこともできる。Python は最初の1回だけ呼ぶ", async () => {
  const app = start();
  const full = {
    isPitch: true,
    outcome: "foul",
    pitchType: 0,
    memo: "'; DROP TABLE",
    speed: 78.5,
    release: 41,
    caught: 58,
  };
  expect((await put(app, change(full))).body).toEqual(full);
  expect((await read(app)).body.inputs["pitch-0001"]).toEqual(full);
  const cleared = await put(app, { before: full, after: EMPTY_INPUT });
  expect([cleared.status, cleared.body]).toEqual([200, EMPTY_INPUT]);
  for (const table of ["pitch_truth", "pitch_speeds", "release_fixes", "catch_fixes"])
    expect(sql(`SELECT * FROM ${table}`)).toEqual([]);
  expect(pitches).toHaveBeenCalledTimes(2); // 保存の前に1回と、画面を開いた1回
});

test("変えた項目だけを書き、確認していない球と前からのメモを残す", async () => {
  sql("INSERT INTO pitch_truth VALUES ('g1', 'pitch-0002', 1, '牽制かも')");
  const app = start();
  await put(app, change({ speed: 80 }));
  expect(sql("SELECT pitch_id FROM pitch_truth")).toEqual([["pitch-0002"]]);
  expect(sql("SELECT * FROM pitch_results")).toEqual([]);
  const before = { ...EMPTY_INPUT, isPitch: true };
  await put(app, change({ isPitch: null }, before), "pitch-0002");
  expect(sql("SELECT is_pitch, memo FROM pitch_truth")).toEqual([[null, "牽制かも"]]);
});

test("「捕球なし」と、まだ直していない球を区別する", async () => {
  const app = start();
  expect((await put(app, change({ caught: "none" }))).body.caught).toBe("none");
  expect(sql("SELECT pitch_id, catch_frame FROM catch_fixes")).toEqual([["pitch-0001", null]]);
  expect((await read(app)).body.inputs["pitch-0001"].caught).toBe("none");
  await put(app, change({ caught: null }, { ...EMPTY_INPUT, caught: "none" }));
  expect(sql("SELECT * FROM catch_fixes")).toEqual([]);
});

test("ほかで先に変わっていたら、上書きせずに知らせる", async () => {
  const app = start();
  await put(app, change({ outcome: "ball" }));
  const late = await put(app, change({ outcome: "foul" }));
  expect([late.status, late.body.error]).toEqual([409, expect.stringContaining("先に変わっています")]);
  expect(sql("SELECT outcome FROM pitch_results")).toEqual([["ball"]]);
});

test.each([
  ["無い結果", { outcome: "home_run" }],
  ["無い球種", { pitchType: 99 }],
  ["速すぎる球", { speed: 780 }],
  ["遅すぎる球", { speed: 7.8 }],
  ["区間の外のリリース", { release: 70 }],
  ["区間の外の捕球", { caught: 70 }],
  ["知らない捕球", { caught: "auto" }],
  ["数でない球速", { speed: "78" }],
  ["知らない項目", { game_id: "g2" }],
])("保存しない: %s", async (_name, after) => {
  const sent = await put(start(), { before: EMPTY_INPUT, after: { ...EMPTY_INPUT, ...after } });
  expect(sent.status).toBe(400);
  expect(sql("SELECT count(*) FROM pitch_results")).toEqual([[0]]);
});

test("無い球、フォルダの外、ほかのサイト、壊れた形を断る", async () => {
  const app = start();
  expect((await put(app, change({ outcome: "ball" }), "pitch-0099")).status).toBe(404);
  expect((await read(app, "..%2Fg1")).status).toBe(404);
  expect((await put(app, change({ outcome: "ball" }), "pitch-0001", "https://evil.example")).status).toBe(403);
  const broken = await request(app)
    .put("/api/games/g1/pitches/pitch-0001")
    .set({ Host: HOST, Origin: `http://${HOST}`, "Content-Type": "application/json" })
    .send("{");
  expect([broken.status, broken.body.error]).toEqual([400, "入力の形が正しくありません"]);
  expect(sql("SELECT count(*) FROM pitch_results")).toEqual([[0]]);
});

test("版の違う保存先には書かない", async () => {
  sql("PRAGMA user_version = 9");
  const sent = await put(start(), change({ outcome: "ball" }));
  expect([sent.status, sent.body.error]).toEqual([409, expect.stringContaining("版が合いません")]);
});
