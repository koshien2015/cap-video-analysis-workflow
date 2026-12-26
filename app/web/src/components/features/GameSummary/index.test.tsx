// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";

import { dashboard, pitchLike } from "../../../test-data";
import { GameSummary } from ".";
import { atBatRow, countRows } from "./useGameSummary";

afterEach(() => {
  cleanup();
  window.location.hash = "";
});

const [first, second] = dashboard.pitches.filter((p) => p.game === "g1");
if (!first || !second) throw new Error("見本の g1 に投球が2球ありません");

test("点を押すと、その球へ進む。コースを読めていない球は数で知らせる", async () => {
  render(<GameSummary data={dashboard} gameId="g1" />);
  const zone = within(screen.getByRole("region", { name: "コース" }));
  expect(zone.getByText("コースを読めていない球 1球")).toBeTruthy();
  const chart = within(zone.getByRole("group", { name: /投手側から見たコース/ }));
  await userEvent.click(chart.getByRole("button"));
  expect(window.location.hash).toBe(`#/games/g1/${first.id}`);
});

test("球種ごとの姿勢、割合、打席、カウントを出す", () => {
  render(<GameSummary data={dashboard} gameId="g1" />);
  expect(screen.getByRole("img", { name: "球種ごとの骨格の重ね合わせ" })).toBeTruthy();
  for (const name of [/球種ごとの結果/, /^打席/, /カウント別の球種/])
    expect(screen.getByRole("heading", { name })).toBeTruthy();
  expect(screen.getAllByRole("link", { name: /から/ }).map((a) => a.getAttribute("href"))).toContain(
    `#/games/g1/${second.id}`,
  );
});

test("色分けを結果に変えられる", async () => {
  render(<GameSummary data={dashboard} gameId="g1" />);
  await userEvent.click(screen.getByRole("button", { name: "結果" }));
  expect(screen.getByText(/ストライク系/)).toBeTruthy();
});

test("絞り込むと、当てはまる球だけにする", async () => {
  render(<GameSummary data={dashboard} gameId="g1" />);
  await userEvent.selectOptions(screen.getByLabelText("球種"), first.type);
  const rates = within(screen.getByRole("heading", { name: /球種ごとの結果/ }).closest("section") as HTMLElement);
  expect(rates.getAllByRole("row")).toHaveLength(2);
});

test("カウント別の数は、合計が球数と合う", () => {
  const counts: ([number, number] | null)[] = [[0, 0], [1, 0], [0, 1], [3, 1], [0, 2], [3, 2], null];
  const rows = countRows(counts.map((count) => pitchLike({ count })));
  expect(rows.map((r) => r.pitches.length)).toEqual([1, 3, 2, 1]);
});

test("要確認の打席は理由を出し、名前が無ければ何人目かで呼ぶ", () => {
  const [atBat] = dashboard.atBats;
  if (!atBat) throw new Error("見本に打席がありません");
  const row = atBatRow(
    { ...atBat, inning: 1, half: "bottom", side: "右打者", status: "要確認", note: "抜けがありそう" },
    [],
  );
  expect([row.title, row.about, row.warning]).toEqual(["1人目", "1回裏 右打者", "要確認: 抜けがありそう"]);
  expect(atBatRow({ ...atBat, batter: "選手1" }, []).title).toBe("選手1");
});

test("同じ試合の映像をまとめ、映像でも絞り込める", async () => {
  const data = {
    ...dashboard,
    games: dashboard.games.map((g, i) => ({ ...g, match: "開幕戦", number: i + 1 })),
    pitches: dashboard.pitches.map((p) => ({ ...p, atBat: "g1/1" })),
  };
  render(<GameSummary data={data} gameId="g2" />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("開幕戦");
  await userEvent.selectOptions(screen.getByLabelText("投手"), "全員");
  const atBats = () => within(screen.getByRole("heading", { name: /^打席/ }).closest("section") as HTMLElement);
  // 映像をまたぐ打席は1つの行に、両方の映像の球を並べる
  const hrefs = atBats()
    .getAllByRole("link", { name: /から|カウント不明/ })
    .map((a) => a.getAttribute("href"));
  expect(hrefs).toEqual(data.pitches.map((p) => `#/games/${p.game}/${p.id}`));
  const total = () => screen.getAllByRole("row").at(-1)?.lastElementChild?.textContent;
  const before = total();
  await userEvent.selectOptions(screen.getByLabelText("映像"), "映像2 g2");
  expect(total()).not.toBe(before);
});

test("球速は測った球だけを平均し、1球も測っていなければ欄を出さない", () => {
  const pitches = [first, { ...second, type: first.type }];
  expect([first.speed, second.speed]).toEqual([78, null]);
  render(<GameSummary data={{ ...dashboard, pitches }} gameId="g1" />);
  expect(screen.getByText("平均 78.0").closest("td")?.textContent).toBe("平均 78.0 最高 781/2球で測定");
  cleanup();
  render(<GameSummary data={{ ...dashboard, pitches: pitches.map((p) => ({ ...p, speed: null })) }} gameId="g1" />);
  expect(screen.queryByText(/^初速/)).toBeNull();
});

test("映像の平均球速は初速と別の列に、推定できた球の数と一緒に出す", () => {
  const pitches = [first, { ...second, type: first.type }];
  render(<GameSummary data={{ ...dashboard, pitches }} gameId="g1" />);
  expect(screen.getByRole("columnheader", { name: /^平均球速/ })).toBeTruthy();
  expect(screen.getByText("約55").closest("td")?.textContent).toBe("約551/2球で推定");
  cleanup();
  render(<GameSummary data={{ ...dashboard, pitches: pitches.map((p) => ({ ...p, meanSpeed: null })) }} gameId="g1" />);
  expect(screen.queryByText(/平均球速/)).toBeNull();
});

test("集計の無い映像を開いても、次にすることが分かる", () => {
  render(<GameSummary data={dashboard} gameId="g9" />);
  expect(screen.getByText(/g9 の集計はまだありません/)).toBeTruthy();
});
