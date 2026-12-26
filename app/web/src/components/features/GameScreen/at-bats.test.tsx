// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { matchSheetSchema, type Fix, type MatchSheet } from "../../../../../shared/at-bats";
import sample from "../../../../../shared/samples/match.json";
import settingsSample from "../../../../../shared/samples/settings.json";
import { agreed, guess, linkOf } from "./at-bats";
import { offline, openScreen } from "./test-screen";

const base = matchSheetSchema.parse(sample);
const [video] = base.videos;
const [row, last] = base.rows;
if (!video || !row || !last) throw new Error("見本に映像か打席がありません");
const [link] = video.links;
if (!link) throw new Error("見本に結び付けがありません");
let match: MatchSheet;
let sent: { method: string; url: string; body: Record<string, unknown> }[];
let refuse: string | null;

beforeEach(() => {
  match = base;
  sent = [];
  refuse = null;
  offline((url, init) => {
    if (url.endsWith("/match")) return Response.json(match);
    if (url.endsWith("/settings") && !init)
      return Response.json({ ...settingsSample, pitches: ["pitch-0001", "pitch-0002"] });
    if (!init?.body) return null;
    if (refuse) return Response.json({ error: refuse }, { status: 400 });
    const body = JSON.parse(String(init.body));
    sent.push({ method: String(init.method), url, body });
    if (url.endsWith("/settings")) return Response.json({ ...settingsSample, values: body.values });
    const fixes: Fix[] | undefined = body.fixes;
    match = {
      ...match,
      videos: match.videos.map((v) =>
        url.includes(`/${v.id}/`) ? { ...v, revision: `${v.revision}+`, fixes: fixes ?? v.fixes } : v,
      ),
    };
    return Response.json(match);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const open = (pitch = "") => openScreen(`#/games/g1${pitch && `/${pitch}`}`);
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const press = (name: string | RegExp) => userEvent.click(button(name));
const lastFixes = () => sent.at(-1)?.body.fixes;

test("入力が済んだ試合は要確認の打席から始め、今の区切りで合っていると決められる", async () => {
  await open();
  expect(window.location.hash).toBe("#/games/g1/pitch-0001");
  expect(button("次の要確認へ（1）")).toBeTruthy();
  expect(screen.getByText(/投球の抜けか/)).toBeTruthy();
  await press("この区切りで合っている");
  await waitFor(() =>
    expect(sent).toEqual([
      {
        method: "PUT",
        url: "/api/games/g1/at-bats",
        body: {
          revision: video.revision,
          fixes: [
            { pitch: "pitch-0001", order: 0 },
            { pitch: "pitch-0006", order: 1 },
          ],
        },
      },
    ]),
  );
});

test("この球から次の打席を始め、元に戻せる", async () => {
  await open("pitch-0004");
  // 今入っている打席の、次の打者から始める
  expect(screen.getByLabelText<HTMLSelectElement>("打者").value).toBe("1");
  await userEvent.selectOptions(screen.getByLabelText("打者"), "0");
  await press("この球から打席を始める");
  await waitFor(() =>
    expect(lastFixes()).toEqual([
      { pitch: "pitch-0004", order: 0 },
      { pitch: "pitch-0006", order: 1 },
    ]),
  );
  expect(window.location.hash).toBe("#/games/g1/pitch-0004");
  await press("打席の直しを元に戻す");
  await waitFor(() => expect(lastFixes()).toEqual(video.fixes));
  // 読んだときの印ではなく、直した後の印を送る
  expect(sent.at(-1)?.body.revision).toBe(`${video.revision}+`);
  await waitFor(() => expect(screen.queryByRole("button", { name: "打席の直しを元に戻す" })).toBeNull());
  await press(/2.*選手2|選手2/);
  await press("自動に戻す");
  await waitFor(() => expect(lastFixes()).toEqual([]));
});

test("守れない直しは理由を出し、元に戻す物は増やさない", async () => {
  await open("pitch-0004");
  refuse = "スコアブックの順に選んでください";
  await press("この球から打席を始める");
  expect((await screen.findByRole("alert")).textContent).toContain(refuse);
  expect(screen.queryByRole("button", { name: "打席の直しを元に戻す" })).toBeNull();
  await press("読み直す");
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

test("スコアブックと結び付け、外せる", async () => {
  match = { ...base, scorebook: "book-1", videos: [{ ...video, links: [] }] };
  await open();
  // 同じ試合の映像に結び付けた記録があれば、URL を貼り直さずに済む
  const url = screen.getByLabelText<HTMLInputElement>(/試合の URL（同じ試合の映像から引き継ぎ）/);
  expect(url.value).toBe("book-1");
  await userEvent.clear(url);
  await userEvent.type(url, "https://cap-scorebook.com/game/x");
  expect(button("結び付ける")).toHaveProperty("disabled", true);
  await userEvent.selectOptions(screen.getByLabelText("映っている攻撃"), "表");
  match = base;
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

test("スコアブックが無くても区切りだけは直せる。決まらない球が残る打席は、合っているとはさせない", async () => {
  match = {
    ...base,
    videos: [{ ...video, links: [], fixes: [] }],
    rows: [{ ...row, batter: null, order: null, pitches: row.pitches.slice(0, 3) }],
  };
  await open("pitch-0002");
  expect(screen.queryByRole("button", { name: "この区切りで合っている" })).toBeNull();
  await press(/^0005/);
  expect(screen.getByText("どの打席か決まらない球")).toBeTruthy();
  expect(screen.queryByLabelText("打者")).toBeNull();
  await press("この球から打席を始める");
  await waitFor(() => expect(lastFixes()).toEqual([{ pitch: "pitch-0005", order: null }]));
});

test("映像に球が無い打席も、あることは分かる", async () => {
  match = { ...base, rows: [...base.rows, { ...last, seq: 3, batter: "選手3", status: "一致", pitches: [] }] };
  await open();
  expect(screen.getByText("映像に球が無い打席 1")).toBeTruthy();
});

test("投手を足し、影響があれば確かめてから保存する", async () => {
  await open();
  await userEvent.click(screen.getByText("投手", { selector: "summary" }));
  await press(await screen.findByRole("button", { name: "投手を足す" }).then(() => "投手を足す"));
  const groups = screen.getAllByRole("group", { name: /^投手 / });
  const added = within(groups.at(-1) as HTMLElement);
  await userEvent.type(added.getByLabelText("名前"), "佐藤");
  await userEvent.selectOptions(added.getByLabelText("チーム"), "相手");
  await press("投手を保存する");
  expect(await screen.findByText("投手を保存しました")).toBeTruthy();
  expect(sent.map((s) => s.body.check)).toEqual([true, false]);
  expect(sent.at(-1)?.body.values).toMatchObject({
    pitchers: expect.arrayContaining([expect.objectContaining({ name: "佐藤", team: "opponent" })]),
  });
});

const second = { ...video, id: "g2", revision: "r2", links: [], fixes: [] };
const across: MatchSheet = {
  ...base,
  videos: [video, second],
  rows: [
    { ...row, pitches: [...row.pitches, { video: "g2", id: "pitch-0001", count: null, booked: "" }] },
    { ...last, pinned: false, pitches: [{ video: "g2", id: "pitch-0002", count: [0, 0], booked: "" }] },
  ],
};

test("映像をまたぐ打席では、始まりのある映像ごとに直しを分け、前の映像の打順を続けて選べる", () => {
  expect(agreed(across, across.rows[0] ?? row)).toEqual([
    { video: "g1", fixes: [{ pitch: "pitch-0001", order: 0 }, ...video.fixes] },
    { video: "g2", fixes: [{ pitch: "pitch-0002", order: 1 }] },
  ]);
  expect(linkOf(across, "g2", "pitch-0001")).toEqual(link);
  expect(guess(across, "g2", "pitch-0001")).toBe(1);
  expect(guess(across, "g2", "pitch-0002")).toBe(1);
  expect(guess(across, "g2", "pitch-0003")).toBe(2);
});

test("打者の最初の候補は、始まりの球ならその打者、途中の球なら次の打者", () => {
  expect(guess(base, "g1", "pitch-0001")).toBe(0);
  expect(guess(base, "g1", "pitch-0003")).toBe(1);
  expect(guess({ ...base, rows: [] }, "g1", "pitch-0003")).toBe(0);
  expect(guess({ ...base, videos: [{ ...video, links: [] }] }, "g1", "pitch-0003")).toBeNull();
});
