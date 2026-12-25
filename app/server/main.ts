import { spawn } from "node:child_process";
import path from "node:path";
import { parseArgs } from "node:util";

import { DEFAULT_PORT } from "../shared/contract";
import { createApp } from "./app";
import { EngineError, pythonEngine } from "./engine";

const root = path.resolve(import.meta.dirname, "../..");
const say = (text: string) => process.stdout.write(`${text}\n`);

function openBrowser(url: string) {
  const [command, ...args] = process.platform === "win32" ? ["explorer.exe", url] : ["open", url];
  spawn(command as string, args, { detached: true, stdio: "ignore" })
    .on("error", () => say(`ブラウザで ${url} を開いてください`))
    .unref();
}

function main() {
  const { values } = parseArgs({
    options: {
      workspace: { type: "string", default: path.join(root, "analysis-workspace") },
      port: { type: "string", default: String(DEFAULT_PORT) },
      open: { type: "boolean", default: false },
    },
  });
  const port = Number(values.port);
  const url = `http://127.0.0.1:${port}/`;
  const workspace = path.resolve(values.workspace);
  const stop = new AbortController();
  const app = createApp({
    engine: pythonEngine(root, workspace, stop.signal),
    workspace,
    web: path.join(root, "app/web/dist"),
    port,
    log: (error) =>
      process.stderr.write(`${error instanceof Error ? (error.stack ?? error.message) : String(error)}\n`),
  });
  const server = app.listen(port, "127.0.0.1", (error?: Error) => {
    if (error) {
      const busy = "code" in error && error.code === "EADDRINUSE";
      say(busy ? `${port} 番は使われています。アプリが開いていれば ${url} をそのまま使えます` : error.message);
      process.exitCode = 1;
      return;
    }
    say(`${url} で動いています。終わるときは、この窓を閉じるか Ctrl+C を押してください`);
    if (values.open) openBrowser(url);
  });
  for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"] as const) {
    process.on(signal, () => {
      stop.abort();
      server.close(() => process.exit());
      server.closeAllConnections();
    });
  }
}

try {
  main();
} catch (error) {
  if (!(error instanceof EngineError)) throw error;
  say(error.message);
  process.exitCode = 1;
}
