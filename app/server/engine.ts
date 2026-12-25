import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { createInterface } from "node:readline";

import type { z } from "zod";

import {
  atBatSheetSchema,
  type AtBatSheet,
  matchSheetSchema,
  type LinkRequest,
  type MatchSheet,
  type SaveFixes,
  type UnlinkRequest,
} from "../shared/at-bats";
import { capSheetSchema, type CapSheet } from "../shared/caps";
import { gamesSchema, type Games, type Match } from "../shared/contract";
import { progressSchema, type Progress } from "../shared/jobs";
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

export interface AnalyzeOptions {
  signal: AbortSignal;
  onProgress: (progress: Progress) => void;
  onLog: (line: string) => void;
}

export interface Engine {
  games(): Promise<Games>;
  /** 何本かの映像を1試合にまとめ、新しい一覧を返す */
  saveMatch(wanted: Match): Promise<Games>;
  /** 入力の画面の材料。inputs.sqlite の準備も済ませる */
  pitches(game: string): Promise<Sheet>;
  buildDashboard(): Promise<void>;
  videos(): Promise<Videos>;
  register(wanted: Register): Promise<Settings>;
  relocate(game: string, path: string): Promise<Settings>;
  settings(game: string): Promise<Settings>;
  saveSettings(game: string, wanted: SaveSettings): Promise<Settings>;
  /** 解析する。途中で止めても、もう一度呼べば続きから動く */
  analyze(game: string, options: AnalyzeOptions): Promise<void>;
  /** この映像が入る試合と、全部の映像を通した打席 */
  match(game: string): Promise<MatchSheet>;
  atBats(game: string): Promise<AtBatSheet>;
  fixAtBats(game: string, wanted: SaveFixes): Promise<AtBatSheet>;
  link(game: string, wanted: LinkRequest): Promise<AtBatSheet>;
  unlink(game: string, wanted: UnlinkRequest): Promise<AtBatSheet>;
  caps(game: string): Promise<CapSheet>;
  /** キャップの軌道を求め、読み取るための画像を切り出す。続きからは動かず、最初からやり直す */
  trackCaps(game: string, options: AnalyzeOptions): Promise<void>;
  /** その時刻の画像（JPEG） */
  frame(game: string, sec: number): Promise<Buffer>;
}

const LAST_LINES = 5;

interface RunOptions {
  signal?: AbortSignal;
  /** 標準入力に渡す文字 */
  input?: string;
  /** 1行出るたびに呼ぶ */
  onOut?: (line: string) => void;
  onErr?: (line: string) => void;
}

/** 自分で書いた「エラー:」の行があれば、そこから後だけを理由にする。 */
function reasonOf(text: string): string {
  const lines = text.trim().split(/\r?\n/);
  const at = lines.findLastIndex((line) => line.startsWith("エラー: "));
  return (at < 0 ? lines.slice(-LAST_LINES) : lines.slice(at)).join("\n").replace(/^エラー: /, "");
}

/** シェルを通さずに起動し、標準出力を返す。失敗したら、標準エラーの終わりを理由にする。 */
export function run(
  command: string,
  args: string[],
  cwd: string,
  { signal, input = "", onOut, onErr }: RunOptions = {},
) {
  return new Promise<Buffer>((resolve, reject) => {
    const env = { ...process.env, PYTHONUTF8: "1", PYTHONPATH: path.join(cwd, "src") };
    const child = spawn(command, args, { cwd, env, signal, windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => out.push(chunk));
    child.stderr.on("data", (chunk: Buffer) => err.push(chunk));
    if (onOut) createInterface({ input: child.stdout }).on("line", onOut);
    if (onErr) createInterface({ input: child.stderr }).on("line", onErr);
    // 読まずに終わった相手へ書くと起きる。理由は終了コードと標準エラーから分かる
    child.stdin.on("error", () => undefined);
    child.stdin.end(input);
    child.on("error", (cause) => {
      // 止めたときは、本当に終わる（close）まで待つ。同じ試合をすぐ始めても、書き込みが重ならない
      if (child.pid !== undefined) return;
      reject(new EngineError(`解析エンジンを起動できません: ${cause.message}`, { cause }));
    });
    child.on("close", (code) => {
      if (code === 0) return resolve(Buffer.concat(out));
      reject(
        new EngineError(
          reasonOf(Buffer.concat(err).toString("utf8")) || `解析エンジンが止まりました（終了コード ${code}）`,
        ),
      );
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
    throw new EngineError("解析エンジンとアプリの版が合いません。アプリを終わらせて、開き直してください", {
      cause: parsed.error,
    });
  }
  return parsed.data;
}

/** 進み具合の行でなければ null。推論の部品も標準出力に書くので、ほかの行が混ざる。 */
export function parseProgress(line: string): Progress | null {
  try {
    return progressSchema.safeParse(JSON.parse(line)).data ?? null;
  } catch {
    return null;
  }
}

export const parseGames = (text: Buffer | string) => parse(text, gamesSchema);
export const parseSheet = (text: Buffer | string) => parse(text, sheetSchema);

export function pythonEngine(root: string, workspace: string, signal?: AbortSignal): Engine {
  const python = findPython(root);
  const call = (module: string, args: string[], options?: RunOptions) =>
    run(python, ["-m", `cap_game_analysis.${module}`, ...args, "--workspace", workspace], root, { signal, ...options });
  // 名前や場所が - で始まっても、引数の名前と取り違えられないように = でつなぐ
  const ask = (command: string, options: Record<string, string>, input?: string, ...flags: string[]) =>
    call("engine", [command, ...Object.entries(options).map(([k, v]) => `--${k}=${v}`), ...flags], { input });
  const settings = async (...args: Parameters<typeof ask>) => parse(await ask(...args), settingsSchema);
  const atBats = async (...args: Parameters<typeof ask>) => parse(await ask(...args), atBatSheetSchema);
  const long = async (command: string, game: string, { signal: stop, onProgress, onLog }: AnalyzeOptions) => {
    await call("engine", [command, `--game=${game}`], {
      signal: signal ? AbortSignal.any([signal, stop]) : stop,
      onOut: (line) => {
        const progress = parseProgress(line);
        if (progress) onProgress(progress);
        else onLog(line);
      },
      onErr: onLog,
    });
  };
  return {
    games: async () => parseGames(await call("engine", ["games"])),
    pitches: async (game) => parseSheet(await call("engine", ["pitches", `--game=${game}`])),
    buildDashboard: async () => void (await call("dashboard", [])),
    videos: async () => parse(await call("engine", ["videos", `--folder=${root}`]), videosSchema),
    saveMatch: async (wanted) => parseGames(await ask("save-match", {}, JSON.stringify(wanted))),
    register: ({ match, add, path: video, playedOn, venue, copyFrom }) =>
      settings(
        "register",
        { match, video, "played-on": playedOn, venue, "copy-from": copyFrom },
        undefined,
        ...(add ? ["--add"] : []),
      ),
    relocate: (game, video) => settings("relocate", { game, video }),
    settings: (game) => settings("settings", { game }),
    saveSettings: (game, { revision, values, check }) =>
      settings("save-settings", { game, revision }, JSON.stringify(values), ...(check ? ["--check"] : [])),
    analyze: (game, options) => long("analyze", game, options),
    match: async (game) => parse(await ask("match", { game }), matchSheetSchema),
    atBats: (game) => atBats("at-bats", { game }),
    fixAtBats: (game, { revision, fixes }) => atBats("fix-at-bats", { game, revision }, JSON.stringify(fixes)),
    link: (game, { revision, scorebook, half, inning, fromPitch }) =>
      atBats("link", { game, revision, scorebook, half, inning: String(inning), "from-pitch": fromPitch }),
    unlink: (game, { revision, fromPitch }) => atBats("unlink", { game, revision, "from-pitch": fromPitch }),
    caps: async (game) => parse(await ask("caps", { game }), capSheetSchema),
    trackCaps: (game, options) => long("track-caps", game, options),
    frame: (game, sec) => call("engine", ["frame", `--game=${game}`, `--sec=${sec}`]),
  };
}
