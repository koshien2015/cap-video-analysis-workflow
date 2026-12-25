// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EMPTY_INPUT, type Change, type PitchInput } from "../../../../../shared/inputs";
import sample from "../../../../../shared/samples/pitches.json";
import { frameAt, timeOf } from "../../../lib/clip";
import { motion } from "../../../test-data";
import { PitchInputs } from "./index";
import { parseSpeed } from "./usePitchInputs";

type Reply = { status: number; body: unknown };
let stored: Record<string, PitchInput>;
let sent: { pitch: string; change: Change }[];
let refuse: ((change: Change) => Reply | null) | null;

beforeEach(() => {
  stored = { "pitch-0001": { ...EMPTY_INPUT, isPitch: false } };
  sent = [];
  refuse = null;
  window.location.hash = "";
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockReturnValue(undefined);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.endsWith("/motion")) return Response.json(motion);
    if (!init) return Response.json({ ...sample, inputs: stored });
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

const open = async (pitch: string | null = null) => {
  render(<PitchInputs gameId="g1" pitchId={pitch} />);
  await screen.findByRole("region", { name: "入力" });
};
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const pressed = (name: string | RegExp) => button(name).getAttribute("aria-pressed") === "true";
const saved = () => screen.findByText("保存しました");

test("まだ入力していない最初の球から始め、結果を選ぶと投球として保存する", async () => {
  await open();
  expect(screen.getByText("pitch-0002")).toBeTruthy();
  await userEvent.click(button(/ボール$/));
  await saved();
  expect(sent).toEqual([
    { pitch: "pitch-0002", change: { before: EMPTY_INPUT, after: { ...EMPTY_INPUT, isPitch: true, outcome: "ball" } } },
  ]);
  expect([pressed("投球"), pressed(/ボール$/)]).toEqual([true, true]);
  expect(button("0002 入力済み")).toBeTruthy();
});

test("キーで結果を選び、次の球へ進み、投球ではないとする", async () => {
  await open("pitch-0002");
  await userEvent.keyboard("4n0");
  await waitFor(() => expect(stored["pitch-0003"]?.isPitch).toBe(false));
  expect(stored["pitch-0002"]?.outcome).toBe("foul");
  expect(window.location.hash).toBe("#/inputs/g1/pitch-0003");
  // 投球ではない区間には、結果を付けない
  await userEvent.keyboard("1");
  expect(button(/空振り/)).toHaveProperty("disabled", true);
  expect(stored["pitch-0003"]?.outcome).toBe("");
});

test("球速は測った球だけに入れ、おかしな値は保存せず、直すまで次へ進ませない", async () => {
  await open("pitch-0002");
  const speed = () => screen.getByLabelText(/^球速/);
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
  await userEvent.selectOptions(screen.getByLabelText(/^球種/), "フォーク");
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
  await waitFor(() => expect(pressed(/ファウル/)).toBe(true));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("保存の間に続けて直しても、順に全部を保存する", async () => {
  await open("pitch-0002");
  fireEvent.click(button(/ボール$/));
  fireEvent.click(button(/ファウル/));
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

test("読み込めなければ理由を出し、読み直せる", async () => {
  const works = globalThis.fetch;
  vi.stubGlobal("fetch", async () => Response.json({ error: "両方が直されています" }, { status: 500 }));
  render(<PitchInputs gameId="g1" pitchId={null} />);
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
