import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import type { z } from "zod";

import { gamesSchema, type Games } from "../shared/contract";
import { sheetSchema, type Sheet } from "../shared/inputs";
import {
  settingsSchema,
  videosSchema,
  type Register,
  type SaveSettings,
  type Settings,
  type Videos,
} from "../shared/setup";

/** 画面にそのまま見せてよい理由。 */
export class EngineError extends Error {}

export interface Engine {
  games(): Promise<Games>;
  /** 入力の画面の材料。inputs.sqlite の準備も済ませる */
  pitches(game: string): Promise<Sheet>;
  buildDashboard(): Promise<void>;
  videos(): Promise<Videos>;
  register(wanted: Register): Promise<Settings>;
  relocate(game: string, path: string): Promise<Settings>;
  settings(game: string): Promise<Settings>;
  saveSettings(game: string, wanted: SaveSettings): Promise<Settings>;
  /** その時刻の画像（JPEG） */
  frame(game: string, sec: number): Promise<Buffer>;
}

const LAST_LINES = 5;

interface RunOptions {
  signal?: AbortSignal;
  /** 標準入力に渡す文字 */
  input?: string;
}

/** シェルを通さずに起動し、標準出力を返す。失敗したら、標準エラーの終わりを理由にする。 */
export function run(command: string, args: string[], cwd: string, { signal, input = "" }: RunOptions = {}) {
  return new Promise<Buffer>((resolve, reject) => {
    const env = { ...process.env, PYTHONUTF8: "1", PYTHONPATH: path.join(cwd, "src") };
    const child = spawn(command, args, { cwd, env, signal, windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => out.push(chunk));
    child.stderr.on("data", (chunk: Buffer) => err.push(chunk));
    // 読まずに終わった相手へ書くと起きる。理由は終了コードと標準エラーから分かる
    child.stdin.on("error", () => undefined);
    child.stdin.end(input);
    child.on("error", (cause) => reject(new EngineError(`解析エンジンを起動できません: ${cause.message}`, { cause })));
    child.on("close", (code) => {
      if (code === 0) return resolve(Buffer.concat(out));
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

function parse<T>(text: Buffer | string, schema: z.ZodType<T>): T {
  let value: unknown;
  try {
    value = JSON.parse(text.toString());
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

export const parseGames = (text: Buffer | string) => parse(text, gamesSchema);
export const parseSheet = (text: Buffer | string) => parse(text, sheetSchema);

export function pythonEngine(root: string, workspace: string, signal?: AbortSignal): Engine {
  const python = findPython(root);
  const call = (module: string, args: string[], input?: string) =>
    run(python, ["-m", `cap_game_analysis.${module}`, ...args, "--workspace", workspace], root, { signal, input });
  // 名前や場所が - で始まっても、引数の名前と取り違えられないように = でつなぐ
  const settings = async (command: string, options: Record<string, string>, input?: string, ...flags: string[]) =>
    parse(
      await call("engine", [command, ...Object.entries(options).map(([k, v]) => `--${k}=${v}`), ...flags], input),
      settingsSchema,
    );
  return {
    games: async () => parseGames(await call("engine", ["games"])),
    pitches: async (game) => parseSheet(await call("engine", ["pitches", `--game=${game}`])),
    buildDashboard: async () => void (await call("dashboard", [])),
    videos: async () => parse(await call("engine", ["videos", `--folder=${root}`]), videosSchema),
    register: ({ game, path: video, playedOn, venue, copyFrom }) =>
      settings("register", { game, video, "played-on": playedOn, venue, "copy-from": copyFrom }),
    relocate: (game, video) => settings("relocate", { game, video }),
    settings: (game) => settings("settings", { game }),
    saveSettings: (game, { revision, values, check }) =>
      settings("save-settings", { game, revision }, JSON.stringify(values), ...(check ? ["--check"] : [])),
    frame: (game, sec) => call("engine", ["frame", `--game=${game}`, `--sec=${sec}`]),
  };
}
