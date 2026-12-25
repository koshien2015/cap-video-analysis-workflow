// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import dashboard from "../../../../../shared/samples/dashboard.json";
import games from "../../../../../shared/samples/games.json";
import type { Build } from "../../../../../shared/contract";
import { DashboardData } from ".";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const old = { ...dashboard, games: [] };
const show = () => render(<DashboardData>{(data) => <p>試合 {data.games.length}</p>}</DashboardData>);

/** results と builds は、呼ばれた順に返す。edits は、作っている間に直された回数 */
function server(first: { exists: boolean; stale: boolean }, results: unknown[], builds: Build[] = [], edits = 0) {
  let state = first;
  let left = edits;
  const queues: Record<string, unknown[]> = {
    "/api/dashboard/build": [...builds],
    "/workspace/dashboard/dashboard.json": [...results],
  };
  const fetch = vi.fn(async (path: string) => {
    const body = path === "/api/games" ? { ...games, dashboard: state } : queues[path]?.shift();
    const build = path === "/api/dashboard/build" ? (body as Build) : null;
    if (build && !build.running && !build.error) state = { exists: true, stale: left-- > 0 };
    return new Response(JSON.stringify(body));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

test("最新なら作り直さずに見せる", async () => {
  const fetch = server({ exists: true, stale: false }, [dashboard]);
  show();
  expect(await screen.findByText("試合 2")).toBeTruthy();
  expect(fetch).not.toHaveBeenCalledWith("/api/dashboard/build", expect.anything());
  expect(screen.queryByRole("status")).toBeNull();
});

test("古ければ前の結果を古いと示して出し、終わったら新しい結果にする", async () => {
  server(
    { exists: true, stale: true },
    [old, dashboard],
    [
      { running: true, error: null },
      { running: false, error: null },
    ],
  );
  show();
  expect(await screen.findByText(/前の結果です（古い）/)).toBeTruthy();
  expect(screen.getByText("試合 0")).toBeTruthy();
  expect(await screen.findByText("試合 2", {}, { timeout: 3000 })).toBeTruthy();
  expect(screen.queryByRole("status")).toBeNull();
});

test("作っている間に直されたら、もう1回だけ作ってから見せる", async () => {
  const done = { running: false, error: null };
  const fetch = server({ exists: true, stale: true }, [old, dashboard], [done, done], 5);
  show();
  expect(await screen.findByText("試合 2")).toBeTruthy();
  expect(fetch.mock.calls.filter(([path]) => path === "/api/dashboard/build")).toHaveLength(2);
});

test("前の版で作った結果は見せずに作り直す", async () => {
  server({ exists: true, stale: true }, [{ version: "dashboard/0.1" }, dashboard], [{ running: false, error: null }]);
  show();
  expect(await screen.findByText("試合 2")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("作り直しに失敗したら、理由と前の結果を出し、もう一度試せる", async () => {
  server(
    { exists: true, stale: true },
    [old, old, dashboard],
    [
      { running: false, error: "g1 の結果が分かりません" },
      { running: false, error: null },
    ],
  );
  show();
  expect((await screen.findByRole("alert")).textContent).toContain("g1 の結果が分かりません");
  expect(screen.getByText("試合 0")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "もう一度試す" }));
  expect(await screen.findByText("試合 2")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});
