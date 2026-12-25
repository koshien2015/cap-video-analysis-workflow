// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import sample from "../../../../../shared/samples/games.json";
import { gamesSchema } from "../../../../../shared/contract";
import { GameList } from ".";
import { toRow } from "./useGameList";

/** 解析の仕事は別に返し、試合の一覧だけを差し替えられるようにする。 */
const serve = (games: () => Promise<Response>, jobs: object[] = []) =>
  vi.stubGlobal("fetch", (path: string) => (path === "/api/jobs" ? Promise.resolve(reply({ jobs })) : games()));
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("進み具合と次にすることを出し、読めない試合は理由を出す", async () => {
  const job = {
    game: "g2",
    kind: "analyze",
    state: "running",
    progress: { stage: "pose", done: 5, total: 8 },
    error: null,
    log: [],
  };
  serve(async () => reply(sample), [job]);
  render(<GameList />);
  const first = within(await screen.findByRole("row", { name: /g1/ }));
  expect(first.getByText("投手板とベースの位置を設定する")).toBeTruthy();
  expect(first.getByText("0 / 2")).toBeTruthy();
  expect(first.getByText("1（仮）")).toBeTruthy();
  expect(first.getByRole("link", { name: /投球の確認と入力/ }).getAttribute("href")).toBe("#/inputs/g1");
  expect(within(screen.getByRole("row", { name: /g3/ })).getByText(/知らない項目/)).toBeTruthy();
  const analyzing = await screen.findByRole("link", { name: "解析中 姿勢の推定 62%" });
  expect(analyzing.getAttribute("href")).toBe("#/setup/g2");
});

test("失敗したら理由を出し、もう一度読み込める", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(reply({ error: "壊れています" }, 500))
    .mockResolvedValueOnce(reply({ ...sample, games: [] }));
  serve(fetch);
  render(<GameList />);
  expect((await screen.findByRole("alert")).textContent).toContain("壊れています");
  await userEvent.click(screen.getByRole("button", { name: "もう一度読み込む" }));
  expect(await screen.findByText(/試合がまだありません/)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("窓に戻ってきたら読み直す", async () => {
  const fetch = vi.fn(async () => reply(sample));
  serve(fetch);
  render(<GameList />);
  await screen.findByRole("row", { name: /g1/ });
  window.dispatchEvent(new Event("focus"));
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
});

test("要確認の打席の数を出し、スコアブックがあれば仮としない", () => {
  const game = gamesSchema.parse(sample).games.find((g) => g.id === "g1");
  if (!game) throw new Error("見本に g1 がありません");
  expect(toRow({ ...game, atBats: 8, atBatsToCheck: 2, scorebook: true }).atBats).toBe("8 要確認 2");
});
