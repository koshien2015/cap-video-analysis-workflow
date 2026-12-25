// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { dashboard, motion, pitchLike } from "../../../test-data";
import { GameAnalysis } from ".";
import { linksOf } from "./useAtBatView";
import { atBatRow, countRows } from "./useGameAnalysis";
import { upToPlate } from "./usePitchView";

beforeEach(() => {
  vi.stubGlobal("fetch", async () => Response.json(motion));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const [first, second] = dashboard.pitches.filter((p) => p.game === "g1");
if (!first || !second) throw new Error("見本の g1 に投球が2球ありません");

test("1試合: 点を押すと、その球へ進む。コースを読めていない球は数で知らせる", async () => {
  render(<GameAnalysis data={dashboard} gameId="g1" pitchId={null} atBatSeq={null} />);
  const zone = within(screen.getByRole("region", { name: "コース" }));
  expect(zone.getByText("コースを読めていない球 1球")).toBeTruthy();
  const chart = within(zone.getByRole("group", { name: /投手側から見たコース/ }));
  await userEvent.click(chart.getByRole("button"));
  expect(window.location.hash).toBe(`#/games/g1/${first.id}`);
});

test("1試合: 球種ごとの姿勢、割合、打席、カウントを出す", () => {
  render(<GameAnalysis data={dashboard} gameId="g1" pitchId={null} atBatSeq={null} />);
  expect(screen.getByRole("img", { name: "球種ごとの骨格の重ね合わせ" })).toBeTruthy();
  for (const name of [/球種ごとの結果/, /^打席/, /カウント別の球種/])
    expect(screen.getByRole("heading", { name })).toBeTruthy();
  expect(screen.getAllByRole("link", { name: /から/ }).map((a) => a.getAttribute("href"))).toContain(
    `#/games/g1/${second.id}`,
  );
});

test("1試合: 色分けを結果に変えられる", async () => {
  render(<GameAnalysis data={dashboard} gameId="g1" pitchId={null} atBatSeq={null} />);
  await userEvent.click(screen.getByRole("button", { name: "結果" }));
  expect(screen.getByText(/ストライク系/)).toBeTruthy();
});

test("1試合: 絞り込むと、当てはまる球だけにする", async () => {
  render(<GameAnalysis data={dashboard} gameId="g1" pitchId={null} atBatSeq={null} />);
  await userEvent.selectOptions(screen.getByLabelText("球種"), first.type);
  const rates = within(screen.getByRole("heading", { name: /球種ごとの結果/ }).closest("section") as HTMLElement);
  expect(rates.getAllByRole("row")).toHaveLength(2);
});

test("1球: 骨格と映像を同じ時刻で出し、前後の球へ進める", () => {
  render(<GameAnalysis data={dashboard} gameId="g1" pitchId={first.id} atBatSeq={null} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("1球目");
  expect(screen.getByRole("link", { name: /次の球/ }).getAttribute("href")).toBe(`#/games/g1/${second.id}`);
  expect(screen.queryByRole("link", { name: /前の球/ })).toBeNull();

  const film = screen.getByLabelText<HTMLVideoElement>(`${first.id} の映像`);
  expect(film.getAttribute("src")).toBe(`/workspace/games/g1/pitches/${first.id}/clip.mp4`);
  Object.defineProperty(film, "readyState", { value: 4 });
  const clip = dashboard.skeletons[first.key]?.clipSec ?? 0;
  fireEvent.loadedMetadata(film);
  expect(film.currentTime).toBeCloseTo(clip);
  const slider = screen.getByLabelText<HTMLInputElement>("リリースからの秒");
  fireEvent.change(slider, { target: { value: slider.min } });
  expect(film.currentTime).toBeCloseTo(clip + Number(slider.value));
});

test("1球: 映像が無ければ、そう知らせて骨格は残す", () => {
  render(<GameAnalysis data={dashboard} gameId="g1" pitchId={first.id} atBatSeq={null} />);
  fireEvent.error(screen.getByLabelText(`${first.id} の映像`));
  expect(screen.getByText("この球の映像はありません。")).toBeTruthy();
  expect(screen.getByRole("img", { name: /投手の骨格/ })).toBeTruthy();
});

test("1球: 分からない値を推定で埋めない", () => {
  const blank = pitchLike({ course: null, curve: null, count: null, outcome: "", atBat: null, side: "", form: {} });
  render(
    <GameAnalysis
      data={{ ...dashboard, pitches: [blank], skeletons: {} }}
      gameId="g1"
      pitchId={blank.id}
      atBatSeq={null}
    />,
  );
  expect(screen.getByText("未入力")).toBeTruthy();
  expect(screen.getByText("コース: 未読")).toBeTruthy();
  expect(screen.getAllByText("測れていない")).toHaveLength(dashboard.metrics.length);
  expect(screen.getByText(/リリースが分からない/)).toBeTruthy();
});

test("無い球や、分析の無い試合を開いても止まらない", () => {
  render(<GameAnalysis data={dashboard} gameId="g1" pitchId="pitch-9999" atBatSeq={null} />);
  expect(screen.getByRole("alert").textContent).toContain("pitch-9999");
  cleanup();
  render(<GameAnalysis data={dashboard} gameId="g9" pitchId={null} atBatSeq={null} />);
  expect(screen.getByText(/g9 の分析はまだありません/)).toBeTruthy();
});

test("軌道は、測ったコースの所で止める", () => {
  const curve: [number, number, number][] = [[0.3, 0, 1.5], [0.4, 0.1, 1.2], [0.5, 0.2, 1], [0.533, 0.3, 0.9]]; // prettier-ignore
  expect(upToPlate(curve, [0.21, 1.01])?.map(([t]) => t)).toEqual([0.3, 0.4, 0.5]);
  expect(upToPlate(curve, null)).toBe(curve);
  expect(upToPlate(null, [0, 1])).toBeNull();
});

test("1打席: 投げた順の配球を出し、押した球を選ぶ", async () => {
  const pitches = [
    { ...first, atBat: "g1/1", count: [0, 0] as [number, number] },
    { ...second, atBat: "g1/1", course: [0.1, 0.8] as [number, number], count: null },
  ];
  render(<GameAnalysis data={{ ...dashboard, pitches }} gameId="g1" pitchId={null} atBatSeq={1} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("1打席目 1人目");
  const [, one, two] = screen.getAllByRole("row");
  expect(one?.textContent).toContain("0-0");
  expect(two?.textContent).toContain("不明");
  await userEvent.click(within(screen.getByRole("region", { name: "配球" })).getByRole("button", { name: /^2球目/ }));
  expect(screen.getByRole("button", { name: "2球目" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("link", { name: "2球目を詳しく見る" }).getAttribute("href")).toBe(`#/games/g1/${second.id}`);
  await userEvent.click(screen.getByRole("button", { name: "全球の軌道" }));
  expect(screen.getByRole("img", { name: /打席の全球の骨格/ })).toBeTruthy();
});

test("1打席: 前後の打席へ進め、1球の画面から打席へ戻れる", () => {
  const [atBat] = dashboard.atBats;
  if (!atBat) throw new Error("見本に打席がありません");
  const data = {
    ...dashboard,
    atBats: [atBat, { ...atBat, key: "g1/2", seq: 2, status: "要確認", note: "抜けがありそう" }],
    pitches: [
      { ...first, atBat: "g1/1" },
      { ...second, atBat: "g1/2" },
    ],
  };
  render(<GameAnalysis data={data} gameId="g1" pitchId={null} atBatSeq={2} />);
  expect(screen.getByRole("link", { name: /前の打席/ }).getAttribute("href")).toBe("#/games/g1/at-bat-1");
  expect(screen.queryByRole("link", { name: /次の打席/ })).toBeNull();
  expect(screen.getByRole("note").textContent).toContain("抜けがありそう");
  cleanup();
  render(<GameAnalysis data={data} gameId="g1" pitchId={second.id} atBatSeq={null} />);
  expect(screen.getByRole("link", { name: /2打席目/ }).getAttribute("href")).toBe("#/games/g1/at-bat-2");
  cleanup();
  render(<GameAnalysis data={data} gameId="g1" pitchId={null} atBatSeq={9} />);
  expect(screen.getByRole("alert").textContent).toContain("9打席目");
});

test("間にコースの分からない球があれば、続けて投げたように結ばない", () => {
  const at = (key: string, course: [number, number] | null) => pitchLike({ key, course });
  expect(linksOf([at("a", [0, 1]), at("b", [0, 1]), at("c", null), at("d", [0, 1])])).toEqual([["a", "b"]]);
});

test("球速は測った球だけを平均し、測っていない球は未入力と出す", () => {
  const pitches = [first, { ...second, type: first.type }].map((p) => ({ ...p, atBat: "g1/1" }));
  expect([first.speed, second.speed]).toEqual([78, null]);
  const show = (data: typeof dashboard, pitchId: string | null, atBatSeq: number | null) => {
    cleanup();
    render(<GameAnalysis data={data} gameId="g1" pitchId={pitchId} atBatSeq={atBatSeq} />);
  };
  show({ ...dashboard, pitches }, null, null);
  expect(screen.getByText("平均 78.0").closest("td")?.textContent).toBe("平均 78.0 最高 781/2球で測定");
  expect(screen.getByRole("link", { name: "投球の確認と入力" }).getAttribute("href")).toBe("#/inputs/g1");
  show({ ...dashboard, pitches }, first.id, null);
  expect(screen.getByText("78 km/h")).toBeTruthy();
  expect(screen.getByRole("link", { name: "入力を直す" }).getAttribute("href")).toBe(`#/inputs/g1/${first.id}`);
  show({ ...dashboard, pitches }, null, 1);
  const cells = screen.getAllByRole("row").map((r) => r.textContent);
  expect(cells[1]).toContain("78 km/h");
  expect(cells[2]).toContain("未入力");
  show({ ...dashboard, pitches: pitches.map((p) => ({ ...p, speed: null })) }, null, null);
  expect(screen.queryByText(/球速/)).toBeNull();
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
