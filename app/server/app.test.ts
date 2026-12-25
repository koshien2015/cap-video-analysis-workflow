import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import request from "supertest";
import { afterAll, beforeAll, expect, test, vi } from "vitest";

import { gamesSchema } from "../shared/contract";
import sample from "../shared/samples/games.json";
import { createApp } from "./app";
import { EngineError, type Engine } from "./engine";
import { fakeEngine } from "./test-engine";

const PORT = 4310;
const HOST = `127.0.0.1:${PORT}`;
const VIDEO = "/workspace/games/試合 1/pitches/pitch-0001/overlay.mp4";
let workspace: string;

beforeAll(() => {
  workspace = mkdtempSync(path.join(tmpdir(), "cap-app-"));
  const pitch = path.join(workspace, "games", "試合 1", "pitches", "pitch-0001");
  mkdirSync(pitch, { recursive: true });
  const caps = path.join(workspace, "games", "試合 1", "reports", "cap-frames", "pitch-0001");
  mkdirSync(caps, { recursive: true });
  writeFileSync(path.join(caps, "120.jpg"), "jpeg");
  writeFileSync(path.join(caps, "..", "index.json"), "{}");
  mkdirSync(path.join(workspace, "dashboard"));
  mkdirSync(path.join(workspace, "web"));
  writeFileSync(path.join(pitch, "overlay.mp4"), "0123456789");
  writeFileSync(path.join(pitch, "pitcher.pose.json"), "{}");
  writeFileSync(path.join(workspace, "inputs.sqlite"), "secret");
  writeFileSync(path.join(workspace, "dashboard", "dashboard.json"), '{"version":"x"}');
  writeFileSync(path.join(workspace, "web", "index.html"), "<h1>アプリ</h1>");
});
afterAll(() => rmSync(workspace, { recursive: true, force: true }));

function start(engine: Partial<Engine> = {}) {
  const full = fakeEngine({
    games: async () => gamesSchema.parse(sample),
    buildDashboard: async () => undefined,
    ...engine,
  });
  return createApp({ engine: full, workspace, web: path.join(workspace, "web"), port: PORT });
}

const get = (app: ReturnType<typeof start>, url: string) => request(app).get(encodeURI(url)).set("Host", HOST);
const post = (app: ReturnType<typeof start>, origin?: string) => {
  const sent = request(app).post("/api/dashboard/build").set("Host", HOST);
  return origin ? sent.set("Origin", origin) : sent;
};

test("試合の一覧を返し、同時に来た要求では1回だけ計算する", async () => {
  const games = vi.fn(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
    return gamesSchema.parse(sample);
  });
  const app = start({ games });
  const server = app.listen(0);
  try {
    const all = await Promise.all([1, 2].map(() => request(server).get("/api/games").set("Host", HOST)));
    expect(all.map((r) => r.body)).toEqual([sample, sample]);
    expect(games).toHaveBeenCalledTimes(1);
  } finally {
    server.close();
  }
});

test("エンジンの理由は見せ、予期しない誤りの中身は見せない", async () => {
  const known = await get(start({ games: () => Promise.reject(new EngineError("設定が壊れています")) }), "/api/games");
  expect([known.status, known.body]).toEqual([500, { error: "設定が壊れています" }]);
  const unknown = await get(start({ games: () => Promise.reject(new Error("C:\\secret")) }), "/api/games");
  expect(unknown.body).toEqual({ error: "予期しない誤りが起きました" });
});

test("ほかのサイトからの要求と、送信元の無い命令を断る", async () => {
  const buildDashboard = vi.fn(async () => undefined);
  const app = start({ buildDashboard });
  expect((await request(app).get("/api/games").set("Host", `evil.example:${PORT}`)).status).toBe(403);
  expect((await get(app, "/api/games").set("Origin", "https://evil.example")).status).toBe(403);
  for (const origin of [undefined, "null", "https://evil.example", "http://127.0.0.1:9999"]) {
    expect((await post(app, origin)).status).toBe(403);
  }
  expect(buildDashboard).not.toHaveBeenCalled();
  expect((await post(app, `http://${HOST}`)).status).toBe(202);
});

test("作り直しは1つだけ動かし、失敗の理由を残し、次に成功すれば消す", async () => {
  const waiting: { done: () => void; fail: (e: Error) => void }[] = [];
  const buildDashboard = vi.fn(() => new Promise<void>((done, fail) => void waiting.push({ done, fail })));
  const app = start({ buildDashboard });
  const state = async () => (await get(app, "/api/dashboard/build")).body;
  await post(app, `http://${HOST}`);
  expect((await post(app, `http://${HOST}`)).body).toEqual({ running: true, error: null });
  expect(buildDashboard).toHaveBeenCalledTimes(1);
  waiting[0]?.fail(new EngineError("球がありません"));
  expect(await state()).toEqual({ running: false, error: "球がありません" });
  await post(app, `http://${HOST}`);
  waiting[1]?.done();
  expect(await state()).toEqual({ running: false, error: null });
});

test("分析の JSON と動画だけを渡し、動画は途中からも渡す", async () => {
  const app = start();
  expect((await get(app, "/workspace/dashboard/dashboard.json")).body).toEqual({ version: "x" });
  const part = await get(app, VIDEO).set("Range", "bytes=2-4");
  expect([part.status, part.headers["content-range"]]).toEqual([206, "bytes 2-4/10"]);
  expect(String(part.body)).toBe("234");
});

test.each([
  "/workspace/inputs.sqlite",
  "/workspace/games/試合 1/pitches/pitch-0001/pitcher.pose.json",
  "/workspace/games/試合 1/pitches/pitch-0009/overlay.mp4",
  "/workspace/games/..%2F..%2Fx/pitches/pitch-0001/overlay.mp4",
  "/workspace/games/..%5Cgames/pitches/pitch-0001/overlay.mp4",
  "/workspace/games/%2e%2e/pitches/pitch-0001/overlay.mp4",
  "/workspace/games/試合 1/cap-frames/pitch-0001/x.jpg",
  "/workspace/games/試合 1/cap-frames/..%2Fpitch-0001/120.jpg",
  "/workspace/games/試合 1/cap-frames/index.json",
  "/api/unknown",
])("渡さない: %s", async (url) => {
  const sent = await request(start())
    .get(url.replaceAll("試合 1", encodeURIComponent("試合 1")))
    .set("Host", HOST);
  expect(sent.status).toBe(404);
});

test("アプリの画面を返す", async () => {
  expect((await get(start(), "/")).text).toContain("アプリ");
});

test("キャップを読むための画像を返す", async () => {
  const url = "/workspace/games/試合 1/cap-frames/pitch-0001/120.jpg";
  const image = await get(start(), url);
  expect([image.status, image.headers["content-type"]]).toEqual([200, "image/jpeg"]);
});
