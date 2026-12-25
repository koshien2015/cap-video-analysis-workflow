// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import sample from "../../shared/samples/games.json";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

test("URL の # で画面を切り替える", async () => {
  const body = { ...sample, dashboard: { exists: true, stale: false } };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body))),
  );
  render(<App />);
  expect(await screen.findByRole("heading", { name: "試合" })).toBeTruthy();
  window.location.hash = "#/analysis";
  expect(await screen.findByTitle("全試合の分析")).toBeTruthy();
  expect(screen.getByRole("link", { name: "全試合の分析" }).getAttribute("aria-current")).toBe("page");
});

test("アプリが止まっていたら、開き直し方を出す", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain("start-app.cmd");
});
