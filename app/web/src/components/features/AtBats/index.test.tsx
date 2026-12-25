// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { atBatSheetSchema, type AtBatSheet } from "../../../../../shared/at-bats";
import sample from "../../../../../shared/samples/at-bats.json";
import { motion } from "../../../test-data";
import { AtBats } from ".";
import { guess } from "./useAtBats";

const base = atBatSheetSchema.parse(sample);
let sheet: AtBatSheet;
let sent: { method: string; url: string; body: Record<string, unknown> }[];
let refuse: string | null;

beforeEach(() => {
  sheet = base;
  sent = [];
  refuse = null;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.endsWith("/motion")) return Response.json(motion);
    if (!init) return Response.json(sheet);
    if (refuse) return Response.json({ error: refuse }, { status: 400 });
    const body = JSON.parse(String(init.body));
    sent.push({ method: String(init.method), url, body });
    sheet = { ...sheet, revision: `${sheet.revision}+`, ...(body.fixes ? { fixes: body.fixes } : {}) };
    return Response.json(sheet);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const open = async () => {
  render(<AtBats gameId="g1" pitchId={null} />);
  await screen.findByRole("heading", { name: "スコアブック" });
};
const press = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
const lastFixes = () => sent.at(-1)?.body.fixes;

test("要確認の打席は、今の区切りで合っていると決められる", async () => {
  await open();
  expect(screen.getByText("2打席、要確認 1")).toBeTruthy();
  await press("この区切りで合っている");
  await screen.findByText("保存しました");
  expect(sent[0]).toEqual({
    method: "PUT",
    url: "/api/games/g1/at-bats",
    body: {
      revision: base.revision,
      fixes: [
        { pitch: "pitch-0001", order: 0 },
        { pitch: "pitch-0006", order: 1 },
      ],
    },
  });
});

test("球を押して次の打席の始まりにし、元に戻せる", async () => {
  await open();
  await press(/^pitch-0004/);
  const panel = within(screen.getByRole("region", { name: "pitch-0004 の直し" }));
  // 今入っている打席の、次の打者から始める
  expect(panel.getByLabelText<HTMLSelectElement>("打者").value).toBe("1");
  await userEvent.selectOptions(panel.getByLabelText("打者"), "0");
  await press("この球から打席を始める");
  await waitFor(() =>
    expect(lastFixes()).toEqual([
      { pitch: "pitch-0004", order: 0 },
      { pitch: "pitch-0006", order: 1 },
    ]),
  );
  expect(screen.queryByRole("region", { name: "pitch-0004 の直し" })).toBeNull();
  await press("元に戻す");
  await waitFor(() => expect(lastFixes()).toEqual(base.fixes));
  expect(screen.getByRole("button", { name: "元に戻す" })).toHaveProperty("disabled", true);
  await press(/^pitch-0006 .*人が決めた始まり/);
  await press("自動に戻す");
  await waitFor(() => expect(lastFixes()).toEqual([]));
});

test("守れない直しは理由を出し、選んだ球はそのままにする", async () => {
  await open();
  refuse = "スコアブックの順に選んでください";
  await press(/^pitch-0004/);
  await press("この球から打席を始める");
  expect((await screen.findByRole("alert")).textContent).toContain(refuse);
  expect(screen.getByRole("region", { name: "pitch-0004 の直し" })).toBeTruthy();
});

test("スコアブックと結び付け、外せる", async () => {
  await open();
  await userEvent.type(screen.getByLabelText("試合の URL"), "https://cap-scorebook.com/game/x");
  expect(screen.getByRole("button", { name: "結び付ける" })).toHaveProperty("disabled", true);
  await userEvent.selectOptions(screen.getByLabelText("映っている攻撃"), "表");
  await press("結び付ける");
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      method: "PUT",
      url: "/api/games/g1/scorebook",
      body: { scorebook: "https://cap-scorebook.com/game/x", half: "top", inning: 1, fromPitch: "" },
    }),
  );
  await press("外す");
  await waitFor(() => expect(sent[1]).toMatchObject({ method: "DELETE", body: { fromPitch: "" } }));
});

test("同じ試合の映像に結び付けた記録があれば、URL を貼り直さずに済む", async () => {
  sheet = { ...base, links: [], scorebook: "book-1" };
  await open();
  expect((screen.getByLabelText(/試合の URL（同じ試合の映像から引き継ぎ）/) as HTMLInputElement).value).toBe("book-1");
});

test("スコアブックが無くても区切りだけは直せ、入らなかった球も出す", async () => {
  const [row] = base.rows;
  if (!row) throw new Error("見本に打席がありません");
  sheet = {
    ...base,
    links: [],
    fixes: [],
    rows: [
      { ...row, batter: null, inning: null, half: null, order: null, status: "仮", pitches: row.pitches.slice(0, 3) },
    ],
  };
  await open();
  expect(screen.getByRole("heading", { name: "どの打席か決まらない球" })).toBeTruthy();
  await press(/^pitch-0005/);
  expect(screen.queryByLabelText("打者")).toBeNull();
  await press("この球から打席を始める");
  await waitFor(() => expect(lastFixes()).toEqual([{ pitch: "pitch-0005", order: null }]));
});

test("打者の最初の候補は、始まりの球ならその打者、途中の球なら次の打者", () => {
  expect(guess(base, "pitch-0001")).toBe(0);
  expect(guess(base, "pitch-0003")).toBe(1);
  expect(guess({ ...base, rows: [] }, "pitch-0003")).toBe(0);
  expect(guess({ ...base, links: [] }, "pitch-0003")).toBeNull();
});

test("打席に分けられない試合では、することを知らせる", async () => {
  sheet = { ...base, rows: [], links: [] };
  await open();
  expect(screen.getByText(/まだ打席に分けられません/)).toBeTruthy();
});

test("決まらない球は投げた順の場所に出し、決まるまで前の打席を合っているとはさせない", async () => {
  const [row, last] = base.rows;
  if (!row || !last) throw new Error("見本に打席がありません");
  sheet = { ...base, rows: [{ ...row, pitches: row.pitches.slice(1, 4) }, last] };
  await open();
  const items = screen.getAllByRole("listitem").map((li) => li.textContent ?? "");
  const loose = items.flatMap((text, i) => (text.includes("どの打席か決まらない球") ? [i] : []));
  expect(loose).toHaveLength(2);
  expect(items[loose[0] ?? 0]).toContain("0001");
  expect(items[loose[1] ?? 0]).toContain("0005");
  expect(screen.queryByRole("button", { name: "この区切りで合っている" })).toBeNull();
});
