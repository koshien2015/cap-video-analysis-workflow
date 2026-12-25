import request from "supertest";
import { expect, test, vi } from "vitest";

import { settingsSchema } from "../shared/setup";
import sample from "../shared/samples/settings.json";
import { createApp } from "./app";
import { EngineError, type AnalyzeOptions } from "./engine";
import { fakeEngine } from "./test-engine";

const PORT = 4310;
const HOST = `127.0.0.1:${PORT}`;
const { revision, values } = settingsSchema.parse(sample);

type Work = (game: string, options: AnalyzeOptions) => Promise<void>;

function start() {
  const calls: (AnalyzeOptions & { kind: string; game: string; finish: () => void; fail: (e: Error) => void })[] = [];
  const saveSettings = vi.fn(async () => settingsSchema.parse(sample));
  const work =
    (kind: string): Work =>
    (game, options) =>
      new Promise<void>((finish, fail) => calls.push({ ...options, kind, game, finish: () => finish(), fail }));
  const engine = fakeEngine({
    saveSettings,
    analyze: work("analyze"),
    trackCaps: work("caps"),
  });
  const app = createApp({ engine, workspace: "none", web: "none", port: PORT });
  const send = (method: "post" | "delete" | "put", url: string, body?: object) =>
    request(app)[method](url).set("Host", HOST).set("Origin", `http://${HOST}`).send(body);
  const jobs = async () => (await request(app).get("/api/jobs").set("Host", HOST)).body.jobs;
  return { calls, jobs, send, saveSettings };
}

test("同時に1つだけ動かし、終わったら次を始める", async () => {
  const { calls, jobs, send } = start();
  expect((await send("post", "/api/games/g1/analysis")).status).toBe(202);
  await send("post", "/api/games/g2/analysis");
  await send("post", "/api/games/g1/analysis");
  calls[0]?.onProgress({ stage: "pose", done: 3, total: 9 });
  calls[0]?.onLog("pose: pitch-0004");
  expect(await jobs()).toEqual([
    {
      game: "g1",
      kind: "analyze",
      state: "running",
      progress: { stage: "pose", done: 3, total: 9 },
      error: null,
      log: ["pose: pitch-0004"],
    },
    { game: "g2", kind: "analyze", state: "waiting", progress: null, error: null, log: [] },
  ]);
  expect(calls.map((c) => c.game)).toEqual(["g1"]);
  calls[0]?.finish();
  await vi.waitFor(() => expect(calls.map((c) => c.game)).toEqual(["g1", "g2"]));
  expect((await jobs()).map((j: { game: string }) => j.game)).toEqual(["g2"]);
});

test("止めたものは、プログラムが終わるまで動いていると数える", async () => {
  const { calls, jobs, send } = start();
  await send("post", "/api/games/g1/analysis");
  await send("post", "/api/games/g2/analysis");
  await send("delete", "/api/games/g1/analysis");
  expect(calls[0]?.signal.aborted).toBe(true);
  expect(calls).toHaveLength(1);
  calls[0]?.fail(new EngineError("止まりました"));
  await vi.waitFor(() => expect(calls).toHaveLength(2));
  await send("post", "/api/games/g3/analysis");
  await send("delete", "/api/games/g3/analysis");
  expect((await jobs()).map((j: { game: string }) => j.game)).toEqual(["g2"]);
});

test("失敗は理由と記録を残し、やり直すと消える", async () => {
  const { calls, jobs, send } = start();
  await send("post", "/api/games/g1/analysis");
  calls[0]?.onLog("detect: 10 フレーム");
  calls[0]?.fail(new EngineError("CUDA を使えませんでした"));
  await vi.waitFor(async () =>
    expect((await jobs())[0]).toMatchObject({
      state: "failed",
      error: "CUDA を使えませんでした",
      log: ["detect: 10 フレーム"],
    }),
  );
  await send("post", "/api/games/g1/analysis");
  expect(await jobs()).toMatchObject([{ state: "running", error: null, log: [] }]);
});

test("解析している間は、その試合の設定と動画を変えさせない", async () => {
  const { send, saveSettings } = start();
  await send("post", "/api/games/g1/analysis");
  const change = { revision, values, check: false };
  expect((await send("put", "/api/games/g1/settings", change)).status).toBe(409);
  expect((await send("put", "/api/games/g1/video", { path: "C:\\a.mp4" })).status).toBe(409);
  expect(saveSettings).not.toHaveBeenCalled();
  expect((await send("put", "/api/games/g2/settings", change)).status).toBe(200);
  expect((await send("post", "/api/games/..%2Fg1/analysis")).status).toBe(404);
});

test("キャップの軌道も同じ順番待ちに並び、止められる", async () => {
  const { calls, jobs, send } = start();
  await send("post", "/api/games/g1/analysis");
  expect((await send("post", "/api/games/g2/cap-track")).status).toBe(202);
  expect((await jobs())[1]).toMatchObject({ game: "g2", kind: "caps", state: "waiting" });
  calls[0]?.finish();
  await vi.waitFor(() => expect(calls.map((c) => c.kind)).toEqual(["analyze", "caps"]));
  calls[1]?.onProgress({ stage: "cap", done: 1, total: 2 });
  expect(await jobs()).toMatchObject([{ progress: { stage: "cap", done: 1, total: 2 } }]);
  await send("delete", "/api/games/g2/analysis");
  expect(calls[1]?.signal.aborted).toBe(true);
});
