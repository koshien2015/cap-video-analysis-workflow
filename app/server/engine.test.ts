import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import { expect, test } from "vitest";

import sample from "../shared/samples/games.json";
import { findPython, parseGames, parseProgress, run } from "./engine";

const text = async (...args: Parameters<typeof run>) => (await run(...args)).toString("utf8");
const node = (code: string) => text(process.execPath, ["-e", code], process.cwd());

test("標準出力を返し、引数はシェルに解釈させない", async () => {
  expect(await node("process.stdout.write('結果')")).toBe("結果");
  const tricky = '& echo "x" %PATH%';
  const args = ["-e", "process.stdout.write(process.argv[1])", tricky];
  expect(await text(process.execPath, args, process.cwd())).toBe(tricky);
  const echo = ["-e", "process.stdin.pipe(process.stdout)"];
  expect(await text(process.execPath, echo, process.cwd(), { input: "投手" })).toBe("投手");
});

test("失敗したら、コマンドが出した理由を使う", async () => {
  await expect(node("console.error('エラー: 試合がありません');process.exit(2)")).rejects.toThrow(/^試合がありません$/);
  await expect(node("process.exit(3)")).rejects.toThrow("終了コード 3");
  await expect(run("ありません.exe", [], process.cwd())).rejects.toThrow("起動できません");
});

test("アプリを閉じたら、動いているエンジンも止める", async () => {
  const stop = new AbortController();
  const running = run(process.execPath, ["-e", "setInterval(() => {}, 1000)"], process.cwd(), { signal: stop.signal });
  stop.abort();
  await expect(running).rejects.toThrow();
});

test("形や版の違う返事は受け取らない", () => {
  expect(parseGames(JSON.stringify(sample)).games).toHaveLength(3);
  expect(() => parseGames("途中で切れた")).toThrow("返事を読めません");
  expect(() => parseGames(JSON.stringify({ ...sample, version: "engine/9" }))).toThrow("版が合いません");
});

test("Python の環境が無ければ、準備を案内する", () => {
  const root = mkdtempSync(path.join(tmpdir(), "cap-python-"));
  try {
    expect(() => findPython(root)).toThrow("README");
    mkdirSync(path.join(root, ".venv/bin"), { recursive: true });
    writeFileSync(path.join(root, ".venv/bin/python"), "");
    expect(findPython(root)).toBe(path.join(root, ".venv/bin/python"));
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test("出た行をすぐ渡し、自分で書いた理由だけを見せる", async () => {
  const out: string[] = [];
  const code =
    "console.log('1');console.log('2');console.error('記録');console.error('エラー: 範囲がありません');process.exit(2)";
  const work = run(process.execPath, ["-e", code], process.cwd(), { onOut: (line) => out.push(line) });
  await expect(work).rejects.toThrow(/^範囲がありません$/);
  expect(out).toEqual(["1", "2"]);
});

test("進み具合に混ざったほかの行で止まらない", () => {
  expect(parseProgress('{"stage":"pose","done":1,"total":9}')).toEqual({ stage: "pose", done: 1, total: 9 });
  for (const line of ["load C:\\Users\\a.onnx with onnxruntime backend", "", "3", '{"stage":"x"}'])
    expect(parseProgress(line)).toBeNull();
});
