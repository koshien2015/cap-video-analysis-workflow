// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import sample from "../../../../../shared/samples/settings.json";
import type { Job } from "../../../../../shared/jobs";
import { settingsSchema, type SaveSettings, type Settings } from "../../../../../shared/setup";
import { GameSetup } from ".";

const base = settingsSchema.parse(sample);
const running: Job = {
  game: "g1",
  kind: "analyze",
  state: "running",
  progress: { stage: "pose", done: 31, total: 50 },
  error: null,
  log: [],
};
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const sent: SaveSettings[] = [];
let stored: Settings;
let jobs: Job[];
const calls: string[] = [];
let answer: (wanted: SaveSettings) => Response;

beforeEach(() => {
  sent.length = 0;
  calls.length = 0;
  jobs = [];
  stored = base;
  answer = ({ values }) => reply({ ...stored, values });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path === "/api/videos") return reply({ version: base.version, videos: [] });
      if (path.endsWith("/analysis")) {
        calls.push(String(init?.method));
        jobs = init?.method === "POST" ? [running] : [];
        return reply({ jobs });
      }
      if (path === "/api/jobs") return reply({ jobs });
      if (init?.method !== "PUT") return reply(stored);
      const body = JSON.parse(String(init.body));
      if (path.endsWith("/video")) return reply({ ...stored, video: base.video });
      sent.push(body);
      return answer(body);
    }),
  );
  // jsdom には無い
  Element.prototype.setPointerCapture = () => undefined;
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 1000, 500));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const press = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
const drag = (from: [number, number], to: [number, number]) => {
  const stage = screen.getByTestId("stage");
  fireEvent.pointerDown(stage, { clientX: from[0], clientY: from[1], button: 0 });
  fireEvent.pointerMove(stage, { clientX: to[0], clientY: to[1] });
  fireEvent.pointerUp(stage);
};

test("範囲をドラッグで、両端を押して決め、影響が無ければそのまま保存する", async () => {
  stored = { ...base, values: { ...base.values, pitcherRoi: null, rubber: [] } };
  render(<GameSetup gameId="g1" />);
  await screen.findByRole("button", { name: /投手の範囲 （まだ）/, pressed: true });
  expect((screen.getByRole("button", { name: "保存する" }) as HTMLButtonElement).disabled).toBe(true);
  drag([600, 400], [100, 300]);
  await press(/投手板/);
  drag([400, 450], [410, 450]);
  drag([200, 450], [200, 450]);
  await press("保存する");
  expect(await screen.findByText("保存しました")).toBeTruthy();
  expect(sent.map((s) => s.check)).toEqual([true, false]);
  expect(sent[1]?.values.pitcherRoi).toEqual([0.1, 0.6, 0.5, 0.2]);
  expect(sent[1]?.values.rubber).toEqual([
    [0.2, 0.9],
    [0.41, 0.9],
  ]);
});

test("影響があれば、確かめてもらうまで保存しない", async () => {
  answer = ({ values, check }) => reply({ ...stored, values, notes: check ? ["最初からやり直します"] : [] });
  render(<GameSetup gameId="g1" />);
  await screen.findByTestId("stage");
  await press(/動きを見る範囲/);
  await press("動きを見る範囲を消す");
  await press("保存する");
  expect((await screen.findByRole("alert")).textContent).toContain("最初からやり直します");
  expect(sent.map((s) => s.check)).toEqual([true]);
  await press("このまま保存する");
  expect(await screen.findByText("保存しました")).toBeTruthy();
  expect(sent.at(-1)).toMatchObject({ check: false, values: { activityRoi: null } });
});

test("断られたら保存したように見せず、直しを残す", async () => {
  stored = { ...base, analyzed: true, pitches: ["pitch-0001"] };
  answer = () => reply({ error: "先に変わっています" }, 400);
  render(<GameSetup gameId="g1" />);
  const name = within(await screen.findByRole("group", { name: "投手 1" })).getByLabelText("名前");
  await userEvent.clear(name);
  await userEvent.type(name, "佐藤");
  await press("保存する");
  expect((await screen.findByRole("alert")).textContent).toContain("先に変わっています");
  expect(screen.queryByText("保存しました")).toBeNull();
  expect((name as HTMLInputElement).value).toBe("佐藤");
});

test("解析の後に、投手を足して球とチームを決める", async () => {
  stored = { ...base, analyzed: true, pitches: ["pitch-0001", "pitch-0002"] };
  render(<GameSetup gameId="g1" />);
  await userEvent.click(await screen.findByRole("button", { name: "投手を足す" }));
  const second = within(screen.getByRole("group", { name: "投手 2" }));
  await userEvent.type(second.getByLabelText("名前"), "佐藤");
  await userEvent.selectOptions(second.getByLabelText("チーム"), "相手");
  await press("保存する");
  await screen.findByText("保存しました");
  expect(sent.at(-1)?.values.pitchers[1]).toEqual({
    name: "佐藤",
    fromPitch: "pitch-0002",
    person: "",
    team: "opponent",
  });
  await press("投手 1 を消す");
  expect(screen.queryByRole("group", { name: "投手 2" })).toBeNull();
});

test("数で直し、時刻を変えると画像を取り直す", async () => {
  if (!base.video) throw new Error("見本に動画がありません");
  stored = { ...base, video: { ...base.video, durationSec: 100 } };
  render(<GameSetup gameId="g1" />);
  const width = await screen.findByLabelText("幅（%）");
  fireEvent.change(width, { target: { value: "40" } });
  expect((width as HTMLInputElement).value).toBe("40");
  await press("+10秒");
  await vi.waitFor(() =>
    expect(screen.getByRole("img", { name: "0:40 の画面" }).getAttribute("src")).toContain("sec=40"),
  );
  fireEvent.error(screen.getByRole("img", { name: "0:40 の画面" }));
  expect(screen.getByText(/取り出せませんでした/)).toBeTruthy();
});

test("動画が無くなっていたら、選び直してもらう", async () => {
  stored = { ...base, video: base.video && { ...base.video, found: false } };
  render(<GameSetup gameId="g1" />);
  expect(await screen.findByRole("heading", { name: "動画が見つかりません" })).toBeTruthy();
  await userEvent.type(screen.getByLabelText(/場所を貼る/), "D:\\a.mkv");
  await press("この動画を使う");
  expect(await screen.findByTestId("stage")).toBeTruthy();
});

test("保存してから解析を始め、止めると続きから動かせる", async () => {
  answer = ({ values, check }) => reply({ ...stored, values, notes: check ? ["範囲が重なっています"] : [] });
  render(<GameSetup gameId="g1" />);
  await screen.findByTestId("stage");
  await press("動きを見る範囲 ✓");
  await press("動きを見る範囲を消す");
  await press("保存して解析する");
  await screen.findByText("範囲が重なっています");
  expect(calls).toEqual([]);
  await press("このまま保存して解析する");
  expect(await screen.findByText("解析中 姿勢の推定 62%")).toBeTruthy();
  expect(sent.at(-1)?.check).toBe(false);
  expect(screen.queryByRole("button", { name: /解析する/ })).toBeNull();
  stored = { ...stored, remaining: ["pose", "verify", "render"], values: sent.at(-1)?.values ?? base.values };
  await press("解析を止める");
  expect(await screen.findByRole("button", { name: "続きから解析する" })).toBeTruthy();
  expect(calls).toEqual(["POST", "DELETE"]);
});

test("解析が終わったら、結果へ進めるようにする", async () => {
  jobs = [running];
  render(<GameSetup gameId="g1" />);
  await screen.findByText(/解析中/);
  jobs = [];
  stored = { ...base, analyzed: true, remaining: [], pitches: ["pitch-0001"] };
  const analysis = within(screen.getByRole("region", { name: "解析" }));
  expect(await analysis.findByRole("link", { name: "試合の画面" }, { timeout: 3000 })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /解析する/ })).toBeNull();
});

test("失敗したら理由と記録を出す。範囲が無ければ始めさせない", async () => {
  jobs = [{ ...running, state: "failed", error: "CUDA を使えませんでした", log: ["detect: 10 フレーム"] }];
  stored = { ...base, values: { ...base.values, batterRoi: null } };
  render(<GameSetup gameId="g1" />);
  expect((await screen.findByRole("alert")).textContent).toContain("CUDA を使えませんでした");
  expect(screen.getByText("detect: 10 フレーム")).toBeTruthy();
  expect((screen.getByRole("button", { name: "解析する" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText("投手と打者の範囲を決めると解析できます")).toBeTruthy();
});
