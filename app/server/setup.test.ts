import request from "supertest";
import { expect, test, vi } from "vitest";

import { gamesSchema } from "../shared/contract";
import { settingsSchema, videosSchema } from "../shared/setup";
import gamesSample from "../shared/samples/games.json";
import settingsSample from "../shared/samples/settings.json";
import videosSample from "../shared/samples/videos.json";
import { createApp } from "./app";
import { EngineError, type Engine } from "./engine";
import { fakeEngine } from "./test-engine";

const PORT = 4310;
const HOST = `127.0.0.1:${PORT}`;
const settings = settingsSchema.parse(settingsSample);
const start = (engine: Partial<Engine>) =>
  createApp({ engine: fakeEngine(engine), workspace: "none", web: "none", port: PORT });
const get = (app: ReturnType<typeof start>, url: string) => request(app).get(url).set("Host", HOST);
const send = (app: ReturnType<typeof start>, method: "put" | "post", url: string, body: object) =>
  request(app)[method](url).set("Host", HOST).set("Origin", `http://${HOST}`).send(body);
const wanted = { match: "g1", add: false, path: "C:\\a.mp4", playedOn: "", venue: "", copyFrom: "" };

test("動画の一覧を返し、選んだ動画を登録する", async () => {
  const register = vi.fn(async () => settings);
  const app = start({ videos: async () => videosSchema.parse(videosSample), register });
  expect((await get(app, "/api/videos")).body).toEqual(videosSample);
  const made = await send(app, "post", "/api/games", wanted);
  expect([made.status, made.body.game]).toEqual([201, "g1"]);
  expect(register).toHaveBeenCalledWith(wanted);
  expect((await send(app, "post", "/api/games", { ...wanted, path: "" })).status).toBe(400);
  expect((await request(app).post("/api/games").set("Host", HOST).send(wanted)).status).toBe(403);
  expect(register).toHaveBeenCalledTimes(1);
});

test("何本かの映像を1試合にまとめ、形の違うものは渡さない", async () => {
  const saveMatch = vi.fn(async () => gamesSchema.parse(gamesSample));
  const app = start({ saveMatch });
  const match = { name: "開幕戦", playedOn: "2026-03-01", venue: "", videos: ["g1", "g2"] };
  expect((await send(app, "put", "/api/matches", match)).body).toEqual(gamesSample);
  expect(saveMatch).toHaveBeenCalledWith(match);
  for (const wrong of [
    { ...match, videos: [] },
    { ...match, name: "" },
  ])
    expect((await send(app, "put", "/api/matches", wrong)).status).toBe(400);
  expect(saveMatch).toHaveBeenCalledTimes(1);
});

test("断った理由は400で返し、故障とは分ける", async () => {
  const refuse = async () => Promise.reject(new EngineError("この動画は g1 として登録済みです"));
  const app = start({ register: refuse, relocate: refuse, saveSettings: refuse });
  const { revision, values } = settings;
  for (const [method, url, body] of [
    ["post", "/api/games", wanted],
    ["put", "/api/games/g1/video", { path: "C:\\b.mp4" }],
    ["put", "/api/games/g1/settings", { revision, values, check: false }],
  ] as const) {
    const sent = await send(app, method, url, body);
    expect([sent.status, sent.body.error]).toEqual([400, "この動画は g1 として登録済みです"]);
  }
});

test("設定を読み書きし、形の違うものは渡さない", async () => {
  const saveSettings = vi.fn(async () => settings);
  const app = start({ settings: async () => settings, saveSettings });
  const { body } = await get(app, "/api/games/g1/settings");
  expect(body).toEqual(settingsSample);
  const change = { revision: body.revision, values: body.values, check: true };
  expect((await send(app, "put", "/api/games/g1/settings", change)).status).toBe(200);
  expect(saveSettings).toHaveBeenCalledWith("g1", change);
  const wrong = { ...change, values: { ...body.values, models: "x" } };
  expect((await send(app, "put", "/api/games/g1/settings", wrong)).status).toBe(400);
  expect((await get(app, "/api/games/..%2Fg1/settings")).status).toBe(404);
  expect(saveSettings).toHaveBeenCalledTimes(1);
});

test("その時刻の画像を返す", async () => {
  const frame = vi.fn(async () => Buffer.from([0xff, 0xd8]));
  const app = start({ frame });
  const image = await get(app, "/api/games/g1/frame?sec=12.5");
  expect([image.headers["content-type"], image.body.length]).toEqual(["image/jpeg", 2]);
  expect(frame).toHaveBeenCalledWith("g1", 12.5);
  for (const sec of ["", "=-1", "=x"]) expect((await get(app, `/api/games/g1/frame?sec${sec}`)).status).not.toBe(200);
});
