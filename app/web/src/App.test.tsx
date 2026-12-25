// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import dashboard from "../../shared/samples/dashboard.json";
import sample from "../../shared/samples/games.json";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

test("URL の # で画面を切り替える", async () => {
  const games = { ...sample, dashboard: { exists: true, stale: false } };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => new Response(JSON.stringify(path === "/api/games" ? games : dashboard))),
  );
  render(<App />);
  expect(await screen.findByRole("heading", { name: "試合" })).toBeTruthy();
  window.location.hash = "#/games/g1";
  expect(await screen.findByRole("heading", { name: "g1" })).toBeTruthy();
  window.location.hash = "#/trends";
  expect(await screen.findByRole("heading", { name: "全試合の傾向" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "全試合の傾向" }).getAttribute("aria-current")).toBe("page");
});

test("アプリが止まっていたら、開き直し方を出す", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain("start-app.cmd");
});
