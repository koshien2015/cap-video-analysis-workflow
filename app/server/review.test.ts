import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import Database from "better-sqlite3";
import request from "supertest";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { atBatSheetSchema, matchSheetSchema } from "../shared/at-bats";
import { capSheetSchema, type CapPoint } from "../shared/caps";
import atBatSample from "../shared/samples/at-bats.json";
import matchSample from "../shared/samples/match.json";
import capSample from "../shared/samples/caps.json";
import { createApp } from "./app";
import { EngineError, type Engine } from "./engine";
import { fakeEngine } from "./test-engine";

const PORT = 4310;
const HOST = `127.0.0.1:${PORT}`;
const SCHEMA = readFileSync(path.join(import.meta.dirname, "../shared/samples/inputs.sql"), "utf8");
const atBats = atBatSheetSchema.parse(atBatSample);
let workspace: string;

beforeEach(() => {
  workspace = mkdtempSync(path.join(tmpdir(), "cap-review-"));
  const db = new Database(path.join(workspace, "inputs.sqlite"));
  db.exec(SCHEMA);
  db.close();
});
afterEach(() => rmSync(workspace, { recursive: true, force: true }));

const start = (engine: Partial<Engine>) =>
  createApp({ engine: fakeEngine(engine), workspace, web: workspace, port: PORT });
const get = (app: ReturnType<typeof start>, url: string) => request(app).get(url).set("Host", HOST);
const send = (app: ReturnType<typeof start>, method: "put" | "delete", url: string, body: object) =>
  request(app)[method](url).set("Host", HOST).set("Origin", `http://${HOST}`).send(body);

test("打席を読み、直しと結び付けをエンジンに渡す", async () => {
  const fixAtBats = vi.fn(async () => atBats);
  const link = vi.fn(async () => atBats);
  const unlink = vi.fn(async () => atBats);
  const app = start({ atBats: async () => atBats, fixAtBats, link, unlink });
  expect((await get(app, "/api/games/g1/at-bats")).body).toEqual(atBatSample);
  const { revision } = atBats;
  const fixes = { revision, fixes: [{ pitch: "pitch-0006", order: 1 }] };
  expect((await send(app, "put", "/api/games/g1/at-bats", fixes)).status).toBe(200);
  expect(fixAtBats).toHaveBeenCalledWith("g1", fixes);
  const wanted = { revision, scorebook: "https://example.com/x", half: "top", inning: 1, fromPitch: "" };
  expect((await send(app, "put", "/api/games/g1/scorebook", wanted)).status).toBe(200);
  expect(link).toHaveBeenCalledWith("g1", wanted);
  expect((await send(app, "put", "/api/games/g1/scorebook", { ...wanted, inning: 0 })).status).toBe(400);
  expect((await send(app, "delete", "/api/games/g1/scorebook", { revision, fromPitch: "" })).status).toBe(200);
  expect(unlink).toHaveBeenCalledWith("g1", { revision, fromPitch: "" });
});

test("試合の画面へ、全部の映像を通した打席を返す", async () => {
  const app = start({ match: async () => matchSheetSchema.parse(matchSample) });
  expect((await get(app, "/api/games/g1/match")).body).toEqual(matchSample);
  expect((await get(app, "/api/games/..%2Fg1/match")).status).toBe(404);
});

test("守れない直しは、理由を付けて400で返す", async () => {
  const app = start({ fixAtBats: async () => Promise.reject(new EngineError("スコアブックの順に選んでください")) });
  const sent = await send(app, "put", "/api/games/g1/at-bats", { revision: "x", fixes: [] });
  expect([sent.status, sent.body.error]).toEqual([400, "スコアブックの順に選んでください"]);
});

const point = (frame: number, bounced = false): CapPoint => ({ frame, x: 180.5, y: 90, bounced });
const URL = "/api/games/g1/caps/pitch-0001";

test("読んだ位置を保存し、空にするとモデルの位置に戻る", async () => {
  const app = start({ caps: async () => capSheetSchema.parse(capSample) });
  expect((await get(app, "/api/games/g1/caps")).body).toEqual({ ...capSample, read: {} });
  const after = [point(50), point(52, true)];
  const sent = await send(app, "put", URL, { before: [], after });
  expect([sent.status, sent.body]).toEqual([200, after]);
  expect((await get(app, "/api/games/g1/caps")).body.read).toEqual({ "pitch-0001": after });
  expect((await send(app, "put", URL, { before: [], after: [] })).status).toBe(409);
  expect((await send(app, "put", URL, { before: after, after: [] })).body).toEqual([]);
  expect((await get(app, "/api/games/g1/caps")).body.read).toEqual({});
});

test("おかしな位置は保存しない", async () => {
  const app = start({ caps: async () => capSheetSchema.parse(capSample) });
  for (const after of [
    [point(999)],
    [point(52), point(50)],
    [point(50, true), point(52)],
    [{ ...point(50), x: "1" }],
  ]) {
    expect((await send(app, "put", URL, { before: [], after })).status).toBe(400);
  }
  expect((await send(app, "put", "/api/games/g1/caps/pitch-0099", { before: [], after: [] })).status).toBe(404);
  expect((await get(app, "/api/games/g1/caps")).body.read).toEqual({});
});
