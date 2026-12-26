// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { capSheetSchema, type CapChange, type CapPoint, type CapSheet } from "../../../../../shared/caps";
import type { Job } from "../../../../../shared/jobs";
import { EMPTY_INPUT } from "../../../../../shared/inputs";
import sample from "../../../../../shared/samples/caps.json";
import pitches from "../../../../../shared/samples/pitches.json";
import { ids, offline, openScreen, type Serve } from "./test-screen";

const base = capSheetSchema.parse(sample);
const [first] = base.pitches;
if (!first) throw new Error("見本に投球がありません");
const auto = [53, 54, 55].map((frame) => ({ frame, x: 200, y: 90 }));
let sheet: CapSheet;
let read: Record<string, CapPoint[]>;
let sent: { pitch: string; change: CapChange }[];
let refuse: boolean;
let jobs: Job[];
/** コースと姿勢が古くないかを確かめた回数 */
let built: number;
/** 自動で求めた捕球のコマ */
let caught: number | null;
const calls: string[] = [];

beforeEach(() => {
  sheet = {
    ...base,
    model: true,
    pitches: [
      { ...first, auto },
      { ...first, id: "pitch-0002" },
    ],
  };
  read = {};
  sent = [];
  jobs = [];
  refuse = false;
  calls.length = 0;
  built = 0;
  caught = null;
  const serve: Serve = (url, init) => {
    if (url.includes("/caps/")) {
      const change: CapChange = JSON.parse(String(init?.body));
      if (refuse) return Response.json({ error: "先に変わっています" }, { status: 409 });
      const pitch = url.split("/").at(-1) ?? "";
      sent.push({ pitch, change });
      read = { ...read, [pitch]: change.after };
      return Response.json(change.after);
    }
    if (url.endsWith("/caps")) return Response.json({ ...sheet, read });
    if (url.endsWith("/cap-track") || url.endsWith("/analysis")) {
      calls.push(`${init?.method} ${url}`);
      jobs =
        init?.method === "POST"
          ? [{ game: "g1", kind: "caps", state: "running", progress: null, error: null, log: [] }]
          : [];
    }
    if (url === "/api/games") built += 1;
    if (url.endsWith("/pitches"))
      return Response.json({
        ...pitches,
        pitches: ids.map((id) => ({ ...pitches.pitches[0], id, caught })),
        inputs: Object.fromEntries(ids.map((id) => [id, { ...EMPTY_INPUT, isPitch: true, outcome: "ball" }])),
        bounces: {},
      });
    if (url === "/api/jobs" || url.endsWith("/cap-track") || url.endsWith("/analysis")) return Response.json({ jobs });
    return null;
  };
  offline(serve);
  // 切り出した範囲は 172,70 から 69×53
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 690, 530));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const open = async (pitch: string | null = null) => {
  await openScreen(`#/caps/g1${pitch ? `/${pitch}` : ""}`);
  await screen.findByRole("region", { name: "軌道を求める" });
};
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const put = (x: number, y: number) => fireEvent.click(screen.getByTestId("stage"), { clientX: x, clientY: y });

test("押した所を元の動画の位置で保存して次のコマへ進み、手が止まったらコースも新しくする", async () => {
  await open("pitch-0002");
  expect(button(/^0002 .*軌道まだ/)).toBeTruthy();
  expect(button(/^49$/).getAttribute("aria-pressed")).toBe("true");
  put(105, 205);
  put(205, 215);
  await waitFor(() => expect(read["pitch-0002"]).toHaveLength(2));
  expect(read["pitch-0002"]).toEqual([
    { frame: 49, x: 182, y: 90, bounced: false },
    { frame: 50, x: 192, y: 91, bounced: false },
  ]);
  expect(screen.getByText("★の近くのコマまで要ります")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /軌道まだ/ })).toBeNull();
  const before = built;
  await waitFor(() => expect(built).toBeGreaterThan(before), { timeout: 3000 });
});

test("モデルの球は位置を引き継いで直し、元にも戻せる", async () => {
  await open("pitch-0001");
  expect(screen.getByText(/モデルが求めたもの/)).toBeTruthy();
  await userEvent.click(button(/^54/));
  await userEvent.keyboard("b");
  await waitFor(() => expect(read["pitch-0001"]?.map((p) => p.bounced)).toEqual([false, true, true]));
  expect(screen.getByText(/床に着いたので/)).toBeTruthy();
  await userEvent.keyboard("{ArrowRight}x");
  await waitFor(() => expect(read["pitch-0001"]).toHaveLength(2));
  await userEvent.click(button("モデルの位置に戻す"));
  await waitFor(() => expect(read["pitch-0001"]).toEqual([]));
});

test("保存できなければ知らせ、直すまで次の球へ進ませない", async () => {
  refuse = true;
  await open("pitch-0002");
  put(100, 100);
  expect((await screen.findByRole("alert")).textContent).toContain("先に変わっています");
  expect(button(/前の球/)).toHaveProperty("disabled", true);
  refuse = false;
  await userEvent.click(button("もう一度保存する"));
  await waitFor(() => expect(sent).toHaveLength(1));
  await userEvent.keyboard("p");
  expect(screen.getByText("pitch-0001")).toBeTruthy();
  expect(window.location.hash).toBe("#/games/g1/pitch-0001");
  await userEvent.keyboard("n");
  expect(screen.getByText("pitch-0002")).toBeTruthy();
});

test("軌道を求める仕事を始めて止められる", async () => {
  await open("pitch-0001");
  await userEvent.click(button("軌道をもう一度求める"));
  expect(await screen.findByText("キャップの軌道を求めています")).toBeTruthy();
  await userEvent.click(button("止める"));
  await waitFor(() => expect(calls).toEqual(["POST /api/games/g1/cap-track", "DELETE /api/games/g1/analysis"]));
});

const mean = () => screen.getByLabelText(/^平均 km/).textContent;

test("軌道を求め終えたら、新しい捕球のコマで平均球速を出す", async () => {
  await open("pitch-0001");
  expect(mean()).toBe("—");
  await userEvent.click(button("軌道をもう一度求める"));
  await screen.findByText("キャップの軌道を求めています");
  caught = 58;
  jobs = [];
  await waitFor(() => expect(mean()).toBe("約55"), { timeout: 4000 });
});

test("床に着いたコマを付けると、保存を待たずに平均球速を消す", async () => {
  caught = 58;
  await open("pitch-0001");
  expect(mean()).toBe("約55");
  await userEvent.click(button(/^54/));
  await userEvent.keyboard("b");
  expect(mean()).toBe("—");
});

test.each([
  [{ placed: false }, /先に、投手板とベース/],
  [{ video: false }, /動画が前の場所にありません/],
  [{ model: false, tracked: false }, /画像だけを切り出す/],
  [{ view: null }, /この球の画像がまだありません/],
  [{ pitches: [{ ...first, moved: true }] }, /リリースが直されています/],
  [{ pitches: [{ ...first, release: null }] }, /リリースのコマが分からない/],
  [{ pitches: [] }, /投球と決めた球だけ読めます/],
])("足りないものを知らせる %#", async (patch, text) => {
  sheet = { ...sheet, ...patch };
  await open("pitch-0001");
  expect(screen.getByText(text)).toBeTruthy();
});

test("失敗した仕事の理由を出す", async () => {
  jobs = [{ game: "g1", kind: "caps", state: "failed", progress: null, error: "動画を読めません", log: ["x"] }];
  await open();
  expect((await screen.findByRole("alert")).textContent).toContain("動画を読めません");
});

test("次の決まっていない球へ飛ぶ", async () => {
  await open("pitch-0001");
  await userEvent.keyboard("u");
  expect(window.location.hash).toBe("#/games/g1/pitch-0002");
  // ほかに残っていなければ押せない
  expect(button(/次の決まっていない球（1）/)).toHaveProperty("disabled", true);
});

test("動画と軌道の直しを、同じ球のまま切り替える", async () => {
  await openScreen("#/games/g1/pitch-0002");
  expect(await screen.findByLabelText("pitch-0002 の映像")).toBeTruthy();
  await userEvent.keyboard("t");
  expect(await screen.findByTestId("stage")).toBeTruthy();
  expect(screen.queryByLabelText("pitch-0002 の映像")).toBeNull();
  // 結果は、そのまま入れられる
  expect(screen.getByRole("group", { name: "結果" })).toBeTruthy();
  await userEvent.click(button(/動画に戻る/));
  expect(screen.getByLabelText("pitch-0002 の映像")).toBeTruthy();
});
