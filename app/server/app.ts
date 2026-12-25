import path from "node:path";

import express, { type ErrorRequestHandler, type RequestHandler } from "express";
import type { z } from "zod";

import { linkSchema, saveFixesSchema, unlinkSchema } from "../shared/at-bats";
import { capChangeSchema, type CapSheet } from "../shared/caps";
import { matchSchema, type Build } from "../shared/contract";
import { changeSchema, type Sheet } from "../shared/inputs";
import { registerSchema, relocateSchema, saveSettingsSchema } from "../shared/setup";
import { readCaps, saveCaps } from "./caps";
import { EngineError, type Engine } from "./engine";
import { createJobs } from "./jobs";
import { clipName, readMotion } from "./motion";
import { checkInput, InputError, readInputs, saveInput } from "./inputs";

interface Options {
  engine: Engine;
  workspace: string;
  web: string;
  port: number;
  /** 画面に出さない失敗の詳しい記録 */
  log?: (error: unknown) => void;
}

/**
 * ほかの Web サイトからの命令と、名前をすり替えた接続（DNS リバインディング）を断る。
 * 読むだけの要求にも選手名が含まれるので、Host はすべての要求で見る。
 */
function sameSite(port: number): RequestHandler {
  const hosts = new Set([`127.0.0.1:${port}`, `localhost:${port}`]);
  return (req, res, next) => {
    const { host = "", origin } = req.headers;
    const reading = req.method === "GET" || req.method === "HEAD";
    const allowed = origin ? hosts.has(origin.replace(/^http:\/\//, "")) : reading;
    if (hosts.has(host) && allowed) return next();
    res.status(403).json({ error: "この PC のアプリの画面からだけ使えます" });
  };
}

/** 名前をフォルダの外へ出る道に使わせない。 */
const isGame = (name: string) => !/[\\/:]|^\./.test(name);
const isPitch = (name: string) => /^pitch-\d{4}$/.test(name);

function body<T>(schema: z.ZodType<T>, value: unknown): T {
  const parsed = schema.safeParse(value);
  if (!parsed.success) throw new InputError(400, "入力の形が正しくありません");
  return parsed.data;
}

/** 人が入れた値を断った理由は、アプリの故障とは分けて返す。 */
const asked = <T>(work: Promise<T>): Promise<T> =>
  work.catch((error: unknown) => {
    throw error instanceof EngineError ? new InputError(400, error.message) : error;
  });

/** 同じ計算を並べて動かさない。動いている間に来た要求は、その結果を待つ。 */
function shared<T>(work: () => Promise<T>): () => Promise<T> {
  let running: Promise<T> | null = null;
  return () => (running ??= work().finally(() => (running = null)));
}

export function createApp({ engine, workspace, web, port, log = () => undefined }: Options) {
  const app = express();
  const games = shared(() => engine.games());
  /** 保存のたびに Python を待たないよう、選択肢と区間を覚えておく。画面を開くたびに新しくする */
  const sheets = new Map<string, Sheet>();
  const capSheets = new Map<string, CapSheet>();
  let build: Build = { running: false, error: null };
  const named = (game: string) => {
    if (!isGame(game)) throw new InputError(404, "試合がありません");
    return game;
  };
  const load = async (game: string) => {
    const sheet = await engine.pitches(named(game));
    sheets.set(game, sheet);
    return sheet;
  };
  const loadCaps = async (game: string) => {
    const sheet = await engine.caps(named(game));
    capSheets.set(game, sheet);
    return sheet;
  };
  const reason = (error: unknown) => {
    log(error);
    return error instanceof EngineError ? error.message : "予期しない誤りが起きました";
  };

  const jobs = createJobs(engine, reason);
  /** 解析が読んでいる設定と動画を、途中で変えさせない。 */
  const idle = (game: string) => {
    if (jobs.isActive(named(game)))
      throw new InputError(409, "解析している間は変えられません。止めてから変えてください");
    return game;
  };

  app.disable("x-powered-by");
  app.use(sameSite(port));
  app.use((_req, res, next) => {
    res.set({ "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Frame-Options": "SAMEORIGIN" });
    next();
  });
  app.use("/api", (_req, res, next) => {
    res.set("Cache-Control", "no-store");
    next();
  });

  app.get("/api/games", async (_req, res) => {
    res.json(await games());
  });
  app.put("/api/matches", express.json({ limit: "64kb" }), async (req, res) => {
    res.json(await asked(engine.saveMatch(body(matchSchema, req.body))));
  });
  app.get("/api/dashboard/build", (_req, res) => {
    res.json(build);
  });
  app.post("/api/dashboard/build", (_req, res) => {
    if (!build.running) {
      build = { running: true, error: null };
      engine.buildDashboard().then(
        () => (build = { running: false, error: null }),
        (error: unknown) => (build = { running: false, error: reason(error) }),
      );
    }
    res.status(202).json(build);
  });
  app.get("/api/games/:game/pitches", async (req, res) => {
    const sheet = await load(req.params.game);
    res.json({ ...sheet, inputs: readInputs(workspace, sheet.game) });
  });
  app.put("/api/games/:game/pitches/:pitch", express.json({ limit: "16kb" }), async (req, res) => {
    const { game } = req.params;
    const sheet = sheets.get(game) ?? (await load(game));
    const pitch = sheet.pitches.find((p) => p.id === req.params.pitch);
    if (!pitch) throw new InputError(404, "その球はありません");
    const change = body(changeSchema, req.body);
    checkInput(sheet, pitch, change.after);
    res.json(saveInput(workspace, game, pitch.id, change));
  });
  const small = express.json({ limit: "64kb" });
  app.get("/api/videos", async (_req, res) => {
    res.json(await engine.videos());
  });
  app.post("/api/games", small, async (req, res) => {
    res.status(201).json(await asked(engine.register(body(registerSchema, req.body))));
  });
  app.put("/api/games/:game/video", small, async (req, res) => {
    res.json(await asked(engine.relocate(idle(req.params.game), body(relocateSchema, req.body).path)));
  });
  app.get("/api/games/:game/settings", async (req, res) => {
    res.json(await engine.settings(named(req.params.game)));
  });
  app.put("/api/games/:game/settings", small, async (req, res) => {
    res.json(await asked(engine.saveSettings(idle(req.params.game), body(saveSettingsSchema, req.body))));
  });
  app.get("/api/jobs", (_req, res) => {
    res.json({ jobs: jobs.list() });
  });
  app.post("/api/games/:game/analysis", (req, res) => {
    jobs.start(named(req.params.game), "analyze");
    res.status(202).json({ jobs: jobs.list() });
  });
  app.delete("/api/games/:game/analysis", (req, res) => {
    jobs.stop(named(req.params.game));
    res.json({ jobs: jobs.list() });
  });
  app.get("/api/games/:game/match", async (req, res) => {
    res.json(await engine.match(named(req.params.game)));
  });
  app.get("/api/games/:game/at-bats", async (req, res) => {
    res.json(await engine.atBats(named(req.params.game)));
  });
  app.put("/api/games/:game/at-bats", express.json({ limit: "256kb" }), async (req, res) => {
    res.json(await asked(engine.fixAtBats(named(req.params.game), body(saveFixesSchema, req.body))));
  });
  app.put("/api/games/:game/scorebook", small, async (req, res) => {
    res.json(await asked(engine.link(named(req.params.game), body(linkSchema, req.body))));
  });
  app.delete("/api/games/:game/scorebook", small, async (req, res) => {
    res.json(await asked(engine.unlink(named(req.params.game), body(unlinkSchema, req.body))));
  });
  app.get("/api/games/:game/caps", async (req, res) => {
    const sheet = await loadCaps(req.params.game);
    res.json({ ...sheet, read: readCaps(workspace, sheet.game) });
  });
  app.put("/api/games/:game/caps/:pitch", small, async (req, res) => {
    const { game } = req.params;
    const sheet = capSheets.get(game) ?? (await loadCaps(game));
    const pitch = sheet.pitches.find((p) => p.id === req.params.pitch);
    if (!pitch) throw new InputError(404, "その球はありません");
    res.json(saveCaps(workspace, game, pitch, body(capChangeSchema, req.body)));
  });
  app.post("/api/games/:game/cap-track", (req, res) => {
    jobs.start(named(req.params.game), "caps");
    res.status(202).json({ jobs: jobs.list() });
  });
  app.get("/api/games/:game/pitches/:pitch/motion", async (req, res) => {
    const { game, pitch } = req.params;
    if (!isPitch(pitch)) throw new InputError(404, "その球はありません");
    res.json(await readMotion(workspace, named(game), pitch));
  });
  app.get("/api/games/:game/frame", async (req, res) => {
    const sec = req.query.sec ? Number(req.query.sec) : Number.NaN;
    if (!Number.isFinite(sec) || sec < 0) throw new InputError(400, "時刻が正しくありません");
    const image = await engine.frame(named(req.params.game), sec);
    res.set("Cache-Control", "private, max-age=600").type("jpeg").send(image);
  });
  app.use("/api", (_req, res) => {
    res.status(404).json({ error: "その操作はありません" });
  });

  // 作業フォルダの中で渡すのは、この3種類だけ。並びはフォルダと同じにする
  app.get("/workspace/dashboard/dashboard.json", (_req, res) => {
    res.set("Cache-Control", "no-cache");
    res.sendFile("dashboard/dashboard.json", { root: workspace });
  });
  app.get("/workspace/games/:game/pitches/:pitch/clip.mp4", (req, res, next) => {
    const { game, pitch } = req.params;
    if (!isPitch(pitch) || !isGame(game)) return next();
    const folder = path.posix.join("games", game, "pitches", pitch);
    // 切り出し直したら、すぐ新しい動画に変わるように、毎回確かめさせる
    res.set("Cache-Control", "no-cache");
    res.sendFile(path.posix.join(folder, clipName(path.join(workspace, folder))), { root: workspace });
  });
  app.get("/workspace/games/:game/cap-frames/:pitch/:frame.jpg", (req, res, next) => {
    const { game, pitch, frame } = req.params;
    if (!isPitch(pitch) || !isGame(game) || !/^\d+$/.test(frame)) return next();
    res.set("Cache-Control", "no-cache");
    res.sendFile(path.posix.join("games", game, "reports", "cap-frames", pitch, `${frame}.jpg`), { root: workspace });
  });
  app.use("/workspace", (_req, res) => {
    res.status(404).json({ error: "ファイルがありません" });
  });

  app.use(express.static(web));

  const failed: ErrorRequestHandler = (error: unknown, _req, res, next) => {
    if (res.headersSent) return next(error);
    if (error instanceof InputError) return void res.status(error.status).json({ error: error.message });
    const status = typeof error === "object" && error !== null && "status" in error ? error.status : null;
    if (status === 404) res.status(404).json({ error: "ファイルがありません" });
    else if (status === 400 || status === 413) res.status(status).json({ error: "入力の形が正しくありません" });
    else res.status(500).json({ error: reason(error) });
  };
  app.use(failed);
  return app;
}
