import path from "node:path";

import express, { type ErrorRequestHandler, type RequestHandler } from "express";

import type { Build } from "../shared/contract";
import { changeSchema, type Sheet } from "../shared/inputs";
import { EngineError, type Engine } from "./engine";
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
  let build: Build = { running: false, error: null };
  const load = async (game: string) => {
    if (!isGame(game)) throw new InputError(404, "試合がありません");
    const sheet = await engine.pitches(game);
    sheets.set(game, sheet);
    return sheet;
  };
  const reason = (error: unknown) => {
    log(error);
    return error instanceof EngineError ? error.message : "予期しない誤りが起きました";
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
    const change = changeSchema.safeParse(req.body);
    if (!change.success) throw new InputError(400, "入力の形が正しくありません");
    checkInput(sheet, pitch, change.data.after);
    res.json(saveInput(workspace, game, pitch.id, change.data));
  });
  app.use("/api", (_req, res) => {
    res.status(404).json({ error: "その操作はありません" });
  });

  // 作業フォルダの中で渡すのは、この2種類だけ。並びはフォルダと同じにする
  app.get("/workspace/dashboard/dashboard.json", (_req, res) => {
    res.set("Cache-Control", "no-cache");
    res.sendFile("dashboard/dashboard.json", { root: workspace });
  });
  app.get("/workspace/games/:game/pitches/:pitch/overlay.mp4", (req, res, next) => {
    const { game, pitch } = req.params;
    if (!isPitch(pitch) || !isGame(game)) return next();
    res.sendFile(path.posix.join("games", game, "pitches", pitch, "overlay.mp4"), { root: workspace });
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
