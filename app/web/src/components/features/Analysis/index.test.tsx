// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import sample from "../../../../../shared/samples/games.json";
import type { Build } from "../../../../../shared/contract";
import { Analysis } from ".";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** builds は、作り始めと、その後の問い合わせに順に返す。 */
function server(dashboard: { exists: boolean; stale: boolean }, builds: Build[] = []) {
  const queue = [...builds];
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    void init;
    const body = path === "/api/games" ? { ...sample, dashboard } : queue.shift();
    return new Response(JSON.stringify(body));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const frame = () => screen.queryByTitle("全試合の分析");

test("最新なら作り直さずに見せる", async () => {
  const fetch = server({ exists: true, stale: false });
  render(<Analysis />);
  await vi.waitFor(() => expect(frame()).toBeTruthy());
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("status")).toBeNull();
});

test("古ければ前の結果を古いと示して出し、終わったら読み込み直す", async () => {
  server({ exists: true, stale: true }, [
    { running: true, error: null },
    { running: false, error: null },
  ]);
  render(<Analysis />);
  expect(await screen.findByText(/前の結果です（古い）/)).toBeTruthy();
  const before = frame();
  expect(before).toBeTruthy();
  await vi.waitFor(() => expect(screen.queryByRole("status")).toBeNull(), { timeout: 3000 });
  expect(frame()).not.toBe(before);
});

test("作り直しに失敗したら、理由と前の結果を出し、もう一度試せる", async () => {
  server({ exists: true, stale: true }, [
    { running: false, error: "g1 の結果が分かりません" },
    { running: false, error: null },
  ]);
  render(<Analysis />);
  expect((await screen.findByRole("alert")).textContent).toContain("g1 の結果が分かりません");
  expect(frame()).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "もう一度試す" }));
  await vi.waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

test("まだ作っていなければ作り、できるまで空の枠を出さない", async () => {
  server({ exists: false, stale: false }, [
    { running: true, error: null },
    { running: false, error: null },
  ]);
  render(<Analysis />);
  expect(await screen.findByText("分析画面を作っています。")).toBeTruthy();
  expect(frame()).toBeNull();
  await vi.waitFor(() => expect(frame()).toBeTruthy(), { timeout: 3000 });
});
