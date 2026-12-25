import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import { expect, test } from "vitest";

import sample from "../shared/samples/games.json";
import { findPython, parseGames, run } from "./engine";

const node = (code: string) => run(process.execPath, ["-e", code], process.cwd());

test("標準出力を返し、引数はシェルに解釈させない", async () => {
  expect(await node("process.stdout.write('結果')")).toBe("結果");
  const text = '& echo "x" %PATH%';
  const args = ["-e", "process.stdout.write(process.argv[1])", text];
  expect(await run(process.execPath, args, process.cwd())).toBe(text);
});

test("失敗したら、コマンドが出した理由を使う", async () => {
  await expect(node("console.error('エラー: 試合がありません');process.exit(2)")).rejects.toThrow(/^試合がありません$/);
  await expect(node("process.exit(3)")).rejects.toThrow("終了コード 3");
  await expect(run("ありません.exe", [], process.cwd())).rejects.toThrow("起動できません");
});

test("アプリを閉じたら、動いているエンジンも止める", async () => {
  const stop = new AbortController();
  const running = run(process.execPath, ["-e", "setInterval(() => {}, 1000)"], process.cwd(), stop.signal);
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
