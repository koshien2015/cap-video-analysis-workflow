import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import type { z } from "zod";

import { gamesSchema, type Games } from "../shared/contract";
import { sheetSchema, type Sheet } from "../shared/inputs";

/** 画面にそのまま見せてよい理由。 */
export class EngineError extends Error {}

export interface Engine {
  games(): Promise<Games>;
  /** 入力の画面の材料。inputs.sqlite の準備も済ませる */
  pitches(game: string): Promise<Sheet>;
  buildDashboard(): Promise<void>;
}

const LAST_LINES = 5;

/** シェルを通さずに起動し、標準出力を返す。失敗したら、標準エラーの終わりを理由にする。 */
export function run(command: string, args: string[], cwd: string, signal?: AbortSignal): Promise<string> {
  return new Promise((resolve, reject) => {
    const env = { ...process.env, PYTHONUTF8: "1", PYTHONPATH: path.join(cwd, "src") };
    const child = spawn(command, args, { cwd, env, signal, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => out.push(chunk));
    child.stderr.on("data", (chunk: Buffer) => err.push(chunk));
    child.on("error", (cause) => reject(new EngineError(`解析エンジンを起動できません: ${cause.message}`, { cause })));
    child.on("close", (code) => {
      if (code === 0) return resolve(Buffer.concat(out).toString("utf8"));
      const reason = Buffer.concat(err).toString("utf8").trim().split(/\r?\n/).slice(-LAST_LINES).join("\n");
      reject(new EngineError(reason.replace(/^エラー: /, "") || `解析エンジンが止まりました（終了コード ${code}）`));
    });
  });
}

export function findPython(root: string): string {
  const found = [".venv/Scripts/python.exe", ".venv/bin/python"].map((p) => path.join(root, p)).find(existsSync);
  if (!found) throw new EngineError("Python の環境がありません。README の「はじめに」の準備をしてください");
  return found;
}

function parse<T>(text: string, schema: z.ZodType<T>): T {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (cause) {
    throw new EngineError("解析エンジンの返事を読めません", { cause });
  }
  const parsed = schema.safeParse(value);
  if (!parsed.success) {
    throw new EngineError(
      "解析エンジンとアプリの版が合いません。アプリを閉じて、start-app.cmd から開き直してください",
      {
        cause: parsed.error,
      },
    );
  }
  return parsed.data;
}

export const parseGames = (text: string) => parse(text, gamesSchema);
export const parseSheet = (text: string) => parse(text, sheetSchema);

export function pythonEngine(root: string, workspace: string, signal?: AbortSignal): Engine {
  const python = findPython(root);
  const call = (module: string, ...args: string[]) =>
    run(python, ["-m", `cap_game_analysis.${module}`, ...args, "--workspace", workspace], root, signal);
  return {
    games: async () => parseGames(await call("engine", "games")),
    pitches: async (game) => parseSheet(await call("engine", "pitches", `--game=${game}`)),
    buildDashboard: async () => void (await call("dashboard")),
  };
}
