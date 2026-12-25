import path from "node:path";

import express, { type ErrorRequestHandler, type RequestHandler } from "express";

import type { Build } from "../shared/contract";
import { EngineError, type Engine } from "./engine";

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

/** 同じ計算を並べて動かさない。動いている間に来た要求は、その結果を待つ。 */
function shared<T>(work: () => Promise<T>): () => Promise<T> {
  let running: Promise<T> | null = null;
  return () => (running ??= work().finally(() => (running = null)));
}

export function createApp({ engine, workspace, web, port, log = () => undefined }: Options) {
  const app = express();
  const games = shared(() => engine.games());
  let build: Build = { running: false, error: null };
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
  app.use("/api", (_req, res) => {
    res.status(404).json({ error: "その操作はありません" });
  });

  // 作業フォルダの中で渡すのは、この2種類だけ。分析画面が ../games/ で動画を探すので、並びはフォルダと同じにする
  app.get("/workspace/dashboard/index.html", (_req, res) => {
    res.set("Cache-Control", "no-cache");
    res.sendFile("dashboard/index.html", { root: workspace });
  });
  app.get("/workspace/games/:game/pitches/:pitch/overlay.mp4", (req, res, next) => {
    const { game, pitch } = req.params;
    if (!/^pitch-\d{4}$/.test(pitch) || /[\\/:]|^\./.test(game)) return next();
    res.sendFile(path.posix.join("games", game, "pitches", pitch, "overlay.mp4"), { root: workspace });
  });
  app.use("/workspace", (_req, res) => {
    res.status(404).json({ error: "ファイルがありません" });
  });

  app.use(express.static(web));

  const failed: ErrorRequestHandler = (error: unknown, _req, res, next) => {
    if (res.headersSent) return next(error);
    const missing = typeof error === "object" && error !== null && "status" in error && error.status === 404;
    if (missing) res.status(404).json({ error: "ファイルがありません" });
    else res.status(500).json({ error: reason(error) });
  };
  app.use(failed);
  return app;
}
