// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EMPTY_INPUT, type Change, type PitchInput } from "../../../../../shared/inputs";
import gamesSample from "../../../../../shared/samples/games.json";
import sample from "../../../../../shared/samples/pitches.json";
import dashboardSample from "../../../../../shared/samples/dashboard.json";
import matchSample from "../../../../../shared/samples/match.json";
import { frameAt, timeOf } from "../../../lib/clip";
import { motion } from "../../../test-data";
import { useRoute } from "../../../useRoute";
import { GameScreen } from "./index";
import { parseSpeed } from "./useGameScreen";

/** 映像2本の試合。1本目の最後の球から2本目へ、2つ目の打席が続く */
const [firstRow] = matchSample.rows;
const pitchesOf = (...ids: [string, number][]) =>
  ids.map(([video, n]) => ({ video, id: `pitch-000${n}`, count: [0, n - 1], booked: "" }));
const twoVideos = {
  ...matchSample,
  name: "開幕戦",
  videos: [...matchSample.videos, { id: "g2", analyzed: true, revision: "r2", links: [], fixes: [] }],
  rows: [
    { ...firstRow, seq: 1, batter: null, result: "三振", pitches: pitchesOf(["g1", 2]) },
    { ...firstRow, seq: 2, batter: null, result: "四球", status: "仮", pitches: pitchesOf(["g1", 3], ["g2", 1]) },
  ],
};

type Reply = { status: number; body: unknown };
let stored: Record<string, PitchInput>;
let match: unknown;
let fresh: boolean;
let bounces: Record<string, number>;
let asked: string[];
let sent: { pitch: string; change: Change }[];
let refuse: ((change: Change) => Reply | null) | null;

beforeEach(() => {
  stored = { "pitch-0001": { ...EMPTY_INPUT, isPitch: false } };
  sent = [];
  asked = [];
  match = { ...matchSample, rows: [] };
  fresh = true;
  bounces = {};
  refuse = null;
  window.location.hash = "";
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockReturnValue(undefined);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.endsWith("/motion")) return Response.json(motion);
    if (url === "/api/jobs") return Response.json({ jobs: [] });
    if (url.endsWith("/match")) {
      asked.push(url);
      return Response.json(match);
    }
    if (url.endsWith("/api/games"))
      return Response.json({ ...gamesSample, dashboard: { ...gamesSample.dashboard, exists: true, stale: !fresh } });
    if (url.endsWith("/api/dashboard/build")) return Response.json({ running: false, error: "計算できません" });
    if (url.endsWith("dashboard.json")) return Response.json(dashboardSample);
    if (!init)
      return Response.json(
        url.includes("/g2/")
          ? { ...sample, game: "g2", inputs: {}, bounces: {} }
          : { ...sample, inputs: stored, bounces },
      );
    const change = JSON.parse(String(init.body)) as Change;
    const pitch = String(url).split("/").at(-1) ?? "";
    const reply = refuse?.(change);
    if (reply) return Response.json(reply.body, { status: reply.status });
    sent.push({ pitch, change });
    stored = { ...stored, [pitch]: change.after };
    return Response.json(change.after);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** 本物のアプリと同じに、選んだ球を URL から受け取る */
function Page() {
  const route = useRoute();
  return "game" in route ? <GameScreen gameId={route.game} pitchId={route.pitch} /> : null;
}
const open = async (pitch: string | null = null) => {
  window.location.hash = `#/games/g1${pitch ? `/${pitch}` : ""}`;
  render(<Page />);
  await screen.findByRole("region", { name: "入力" });
};
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const outcome = (name: RegExp) => within(screen.getByRole("group", { name: "結果" })).getByRole("button", { name });
const pressed = (name: string | RegExp) => button(name).getAttribute("aria-pressed") === "true";
const saved = () => screen.findByText("保存しました");

test("まだ入力していない最初の球から始め、結果を選ぶと投球として保存する", async () => {
  await open();
  expect(screen.getByText("pitch-0002")).toBeTruthy();
  await userEvent.click(outcome(/ボール/));
  await saved();
  expect(sent).toEqual([
    { pitch: "pitch-0002", change: { before: EMPTY_INPUT, after: { ...EMPTY_INPUT, isPitch: true, outcome: "ball" } } },
  ]);
  expect([pressed("投球"), outcome(/ボール/).getAttribute("aria-pressed") === "true"]).toEqual([true, true]);
  expect(button("0002 ボール 入力済み")).toBeTruthy();
});

test("キーで結果を選び、次の球へ進み、投球ではないとする", async () => {
  await open("pitch-0002");
  await userEvent.keyboard("4n0");
  await waitFor(() => expect(stored["pitch-0003"]?.isPitch).toBe(false));
  expect(stored["pitch-0002"]?.outcome).toBe("foul");
  expect(window.location.hash).toBe("#/games/g1/pitch-0003");
  // 投球ではない区間には、結果を付けない
  await userEvent.keyboard("1");
  expect(outcome(/空振り/)).toHaveProperty("disabled", true);
  expect(stored["pitch-0003"]?.outcome).toBe("");
});

test("球速は測った球だけに入れ、おかしな値は保存せず、直すまで次へ進ませない", async () => {
  await open("pitch-0002");
  const speed = () => screen.getByLabelText(/^初速/);
  await userEvent.type(speed(), "780{Enter}");
  expect(screen.getByRole("alert").textContent).toBe("20〜200 の数で入れてください");
  expect(button(/次の球/)).toHaveProperty("disabled", true);
  expect(sent).toEqual([]);
  await userEvent.clear(speed());
  await userEvent.type(speed(), "７８.５{Enter}");
  await saved();
  expect(sent[0]?.change.after).toEqual({ ...EMPTY_INPUT, speed: 78.5 });
  expect(screen.queryByRole("alert")).toBeNull();
  await userEvent.clear(speed());
  await userEvent.tab();
  await waitFor(() => expect(stored["pitch-0002"]?.speed).toBeNull());
});

test("文字を打っている間は、数字キーで結果を変えない", async () => {
  await open("pitch-0002");
  await userEvent.type(screen.getByLabelText("メモ"), "1n 低い{Enter}");
  await saved();
  expect(stored["pitch-0002"]).toEqual({ ...EMPTY_INPUT, memo: "1n 低い" });
  await userEvent.selectOptions(screen.getByRole("combobox", { name: /^球種/ }), "フォーク");
  await waitFor(() => expect(stored["pitch-0002"]?.pitchType).toBe(5));
});

test("保存できなければ知らせて先へ進ませず、もう一度保存できる", async () => {
  await open("pitch-0002");
  refuse = () => ({ status: 500, body: { error: "書けません" } });
  await userEvent.keyboard("2");
  expect((await screen.findByRole("alert")).textContent).toContain("書けません");
  expect(screen.queryByText("保存しました")).toBeNull();
  await userEvent.keyboard("n");
  expect(screen.getByText("pitch-0002")).toBeTruthy();
  expect(button(/^0003/)).toHaveProperty("disabled", true);
  refuse = null;
  await userEvent.click(button("もう一度保存する"));
  await saved();
  expect(stored["pitch-0002"]?.outcome).toBe("ball");
});

test("ほかで先に変わっていたら、読み直してその内容を出す", async () => {
  await open("pitch-0002");
  stored = { ...stored, "pitch-0002": { ...EMPTY_INPUT, isPitch: true, outcome: "foul" } };
  refuse = () => ({ status: 409, body: { error: "先に変わっています" } });
  await userEvent.keyboard("2");
  await userEvent.click(await screen.findByRole("button", { name: "直しを捨てて読み直す" }));
  await waitFor(() => expect(outcome(/ファウル/).getAttribute("aria-pressed") === "true").toBe(true));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("保存の間に続けて直しても、順に全部を保存する", async () => {
  await open("pitch-0002");
  fireEvent.click(outcome(/ボール/));
  fireEvent.click(outcome(/ファウル/));
  fireEvent.click(button(/次の球/));
  fireEvent.keyDown(document, { key: "1" });
  await waitFor(() => expect(stored["pitch-0003"]?.outcome).toBe("called_strike"));
  expect(stored["pitch-0002"]?.outcome).toBe("foul");
  expect(sent.map((s) => s.change.before.outcome)).toEqual(["", "ball", ""]);
});

test("リリースを今のコマに直し、自動に戻せる", async () => {
  await open("pitch-0002");
  const video = screen.getByLabelText("pitch-0002 の映像") as HTMLVideoElement;
  fireEvent.loadedMetadata(video);
  expect(video.currentTime).toBeCloseTo(40 / 30 - 0.7);
  await userEvent.click(button("リリースのコマを見る"));
  await userEvent.click(button("1コマ進める"));
  await userEvent.click(button("今のコマに直す"));
  await waitFor(() => expect(stored["pitch-0002"]?.release).toBe(41));
  await userEvent.click(button("自動に戻す"));
  await waitFor(() => expect(stored["pitch-0002"]?.release).toBeNull());
});

const caught = () => screen.getByRole("group", { name: "捕球" }).textContent;
const mean = () => screen.getByLabelText(/^平均 km/).textContent;

test("自動の捕球と平均球速を、スピードガンの初速とは別の欄に出す", async () => {
  await open("pitch-0002");
  expect(caught()).toContain("捕球 58 コマ目（自動）");
  await waitFor(() => expect(mean()).toBe("約55"));
  expect(screen.getByLabelText(/^初速/)).toHaveProperty("value", "");
});

test("捕球を今のコマに直し、捕球なしにし、自動に戻せる", async () => {
  await open("pitch-0002");
  fireEvent.loadedMetadata(screen.getByLabelText("pitch-0002 の映像"));
  await userEvent.click(button("捕球のコマを見る"));
  await userEvent.click(button("1コマ進める"));
  await userEvent.keyboard("c");
  await waitFor(() => expect(stored["pitch-0002"]?.caught).toBe(59));
  expect(caught()).toContain("捕球 59 コマ目（直した）");
  await userEvent.click(button("捕球なし"));
  await waitFor(() => expect(stored["pitch-0002"]?.caught).toBe("none"));
  expect(caught()).toContain("捕球 なし（直した）");
  await userEvent.click(button("自動の判定に戻す"));
  await waitFor(() => expect(stored["pitch-0002"]?.caught).toBeNull());
});

test("リリースより前のコマは捕球にせず、理由を出す", async () => {
  await open("pitch-0002");
  await userEvent.click(button("リリースのコマを見る"));
  await userEvent.click(button(/ここで捕球/));
  expect(screen.getByRole("alert").textContent).toContain("リリースより後");
  expect(sent).toEqual([]);
  await userEvent.click(button("1コマ進める"));
  await userEvent.click(button(/ここで捕球/));
  await waitFor(() => expect(stored["pitch-0002"]?.caught).toBe(41));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("捕球かリリースを直すと、分析を作り直すのを待たずに平均球速が変わる", async () => {
  fresh = false;
  await open("pitch-0002");
  expect(mean()).toBe("約55");
  await userEvent.click(button("捕球のコマを見る"));
  await userEvent.click(button("1コマ進める"));
  await userEvent.keyboard("c");
  expect(mean()).toBe("約52");
  await userEvent.click(button("リリースのコマを見る"));
  await userEvent.click(button("1コマ進める"));
  await userEvent.click(button("今のコマに直す"));
  expect(mean()).toBe("約55");
  await userEvent.click(button("捕球なし"));
  expect(mean()).toBe("—");
});

test("捕球の前に床に着いた球には、平均球速を出さない", async () => {
  bounces = { "pitch-0002": 58 };
  await open("pitch-0002");
  expect(caught()).toContain("捕球 58 コマ目（自動）");
  expect(mean()).toBe("—");
});

test("結果を入れていない球は、スコアブックの結果で捕手まで届いたかを決める", async () => {
  match = {
    ...twoVideos,
    rows: [{ ...firstRow, pitches: [{ video: "g1", id: "pitch-0002", count: null, booked: "foul" }] }],
  };
  await open("pitch-0002");
  expect(caught()).toContain("捕手まで届かない結果");
  expect(mean()).toBe("—");
  await userEvent.keyboard("2");
  expect(mean()).toBe("約55");
});

test("捕手まで届かない結果にすると、自動の捕球を使わない", async () => {
  await open("pitch-0002");
  await userEvent.keyboard("4");
  expect(caught()).toContain("捕手まで届かない結果");
  expect(button("捕球のコマを見る")).toHaveProperty("disabled", true);
  expect(mean()).toBe("—");
  await userEvent.keyboard("2");
  expect(caught()).toContain("58 コマ目（自動）");
  expect(mean()).toBe("約55");
});

test("投球練習では、捕球の欄を出さず、キーも受け付けない", async () => {
  await open("pitch-0002");
  await userEvent.keyboard("8");
  await saved();
  expect(screen.queryByRole("group", { name: "捕球" })).toBeNull();
  await userEvent.keyboard("c");
  expect(sent).toHaveLength(1);
});

test("自動で決まらなかった球は、そう書く", async () => {
  await open("pitch-0003");
  expect(caught()).toContain("自動では決まらなかった");
  expect(mean()).toBe("—");
});

test("読み込めなければ理由を出し、読み直せる", async () => {
  const works = globalThis.fetch;
  vi.stubGlobal("fetch", async () => Response.json({ error: "両方が直されています" }, { status: 500 }));
  window.location.hash = "#/games/g1";
  render(<Page />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("両方が直されています");
  vi.stubGlobal("fetch", works);
  await userEvent.click(within(alert).getByRole("button"));
  await screen.findByRole("region", { name: "入力" });
  expect(screen.queryByRole("alert")).toBeNull();
});

test("コマの番号と時刻を行き来しても、ずれない", () => {
  const pitch = { id: "p", startFrame: 1000, endFrame: 1200, release: null, zoom: [50, 50] as [number, number] };
  for (const fps of [29.97, 30, 59.94]) {
    for (let f = 1000; f < 1200; f += 1) expect(frameAt(timeOf(f, fps, pitch), fps, pitch)).toBe(f);
  }
  expect(frameAt(99, 30, pitch)).toBe(1199);
});

test("球速の読み取り", () => {
  expect(["", " 78 ", "20", "200", "19.9", "201", "はやい", "1e999"].map((t) => parseSpeed(t, [20, 200]))).toEqual([
    null,
    78,
    20,
    200,
    undefined,
    undefined,
    undefined,
    undefined,
  ]);
});

test("全部の映像の打席を並べ、映像をまたぐ打席を続けて見て、選んだ球を URL に残す", async () => {
  match = twoVideos;
  await open("pitch-0003");
  const list = within(screen.getByRole("navigation", { name: "打席と球" }));
  expect(list.getByRole("region", { name: "映像2" })).toBeTruthy();
  expect(list.getByRole("button", { name: /2人目 四球（続き）/ })).toBeTruthy();
  expect(screen.getByRole("heading", { level: 2, name: /2人目.*1球目/ })).toBeTruthy();
  await userEvent.keyboard("n");
  expect(window.location.hash).toBe("#/games/g2/pitch-0001");
  expect(await screen.findByRole("heading", { level: 2, name: /2人目.*2球目/ })).toBeTruthy();
  expect(screen.getByLabelText("pitch-0001 の映像").getAttribute("src")).toContain("/g2/");
  expect(asked).toHaveLength(1);
  await userEvent.click(list.getByRole("button", { name: /1人目 三振/ }));
  expect(window.location.hash).toBe("#/games/g1/pitch-0002");
});

test("投球ではないとしたのを取り消した後、前と同じ結果を選び直せる", async () => {
  stored = { ...stored, "pitch-0002": { ...EMPTY_INPUT, isPitch: true, outcome: "ball" } };
  await open("pitch-0002");
  await userEvent.keyboard("00");
  expect(outcome(/ボール/).getAttribute("aria-pressed")).toBe("false");
  await userEvent.keyboard("2");
  await waitFor(() => expect(sent.at(-1)?.change.after).toMatchObject({ isPitch: true, outcome: "ball" }));
});

test("保存したら打席を数え直す", async () => {
  await open("pitch-0002");
  expect(screen.getByText("未確認 2区間")).toBeTruthy();
  match = twoVideos;
  await userEvent.keyboard("3");
  expect(await screen.findByRole("button", { name: /1人目 三振/ })).toBeTruthy();
});

test("投球ではない区間は隠し、頼めば出す", async () => {
  await open("pitch-0002");
  expect(screen.queryByRole("button", { name: /^0001/ })).toBeNull();
  await userEvent.click(screen.getByRole("checkbox", { name: /投球ではない区間と練習も出す（1）/ }));
  expect(button("0001 投球ではない")).toBeTruthy();
});

test("映像、コース、姿勢を1つの画面に出し、姿勢は映像の時刻に合わせる", async () => {
  match = { ...matchSample, rows: [{ ...firstRow, pitches: pitchesOf(["g1", 2], ["g1", 3]) }] };
  await open("pitch-0002");
  const pose = await screen.findByRole("img", { name: /投手の骨格/ });
  expect(
    within(screen.getByRole("region", { name: "コース" })).getByRole("group", { name: /コースと軌道/ }),
  ).toBeTruthy();
  const video = screen.getByLabelText<HTMLVideoElement>("pitch-0002 の映像");
  const before = pose.innerHTML;
  fireEvent.change(screen.getByLabelText("再生の位置"), { target: { value: "0.34" } });
  expect(video.currentTime).toBeCloseTo(0.34);
  fireEvent(video, new Event("seeked"));
  expect(pose.innerHTML).not.toBe(before);
  // 映像が無くても、つまみで姿勢を動かせる
  fireEvent.error(video);
  expect(screen.getByText("この球の映像がありません。")).toBeTruthy();
  const still = pose.innerHTML;
  fireEvent.change(screen.getByLabelText("再生の位置"), { target: { value: "1.2" } });
  expect(pose.innerHTML).not.toBe(still);
});

test("3Dの軌道をコースの図と一緒に出し、キャップを映像の時刻に合わせる", async () => {
  match = { ...matchSample, rows: [{ ...firstRow, pitches: pitchesOf(["g1", 2], ["g1", 3]) }] };
  await open("pitch-0002");
  const viewer = await screen.findByRole("group", { name: "3Dの軌道（推定）" });
  expect(viewer.textContent).toContain("捕球のコマから");
  await userEvent.click(within(viewer).getByRole("button", { name: "横" }));
  const cap = () => Number(viewer.querySelector('[data-part="cap"]')?.getAttribute("cx"));
  expect(viewer.querySelectorAll('[data-part="path"]')).toHaveLength(1);
  const { clipSec } = dashboardSample.skeletons["g1/pitch-0002"];
  // 映像が無くても、つまみで動かせる
  fireEvent.error(screen.getByLabelText("pitch-0002 の映像"));
  const slide = (sec: number) =>
    fireEvent.change(screen.getByLabelText("再生の位置"), { target: { value: String(clipSec + sec) } });
  slide(0.2);
  const early = cap();
  slide(0.4);
  expect(cap()).toBeGreaterThan(early);
});

test("コースと姿勢を新しくできなくても、入力は続けられる", async () => {
  fresh = false;
  await open("pitch-0002");
  expect((await screen.findByRole("alert")).textContent).toContain("計算できません");
  expect(button("もう一度計算する")).toBeTruthy();
  await userEvent.keyboard("2");
  await saved();
  expect(stored["pitch-0002"]?.outcome).toBe("ball");
});

test("片方の映像が解析前でも、読めなくても、もう片方を使える", async () => {
  match = {
    ...twoVideos,
    videos: [...matchSample.videos, { id: "g3", analyzed: false, revision: "r3", links: [], fixes: [] }],
    rows: [],
  };
  await open("pitch-0002");
  expect(screen.getByRole("link", { name: "範囲を決めて解析する" }).getAttribute("href")).toBe("#/setup/g3");
});
