// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import games from "../../../../../shared/samples/games.json";
import settings from "../../../../../shared/samples/settings.json";
import videos from "../../../../../shared/samples/videos.json";
import { RegisterVideo } from ".";
import { nameFrom } from "./useRegisterVideo";

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const fresh = { ...videos.videos[0], path: "C:\\動画\\b.mkv", name: "b.mkv", game: null };

function serve(register: () => Response) {
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return register();
    return reply(path === "/api/videos" ? { ...videos, videos: [...videos.videos, fresh] } : games);
  });
  vi.stubGlobal("fetch", fetch);
  return () => JSON.parse(String(fetch.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

test("動画を選ぶと名前の案が入り、登録すると位置の画面へ進む", async () => {
  const body = serve(() => reply(settings, 201));
  render(<RegisterVideo />);
  expect((await screen.findByRole("link", { name: "g1" })).getAttribute("href")).toBe("#/setup/g1");
  await userEvent.click(screen.getByRole("radio", { name: "b.mkv" }));
  expect((screen.getByLabelText(/試合の名前/) as HTMLInputElement).value).toBe("b");
  await userEvent.selectOptions(screen.getByLabelText("位置の設定"), "g1");
  await userEvent.click(screen.getByRole("button", { name: "登録して位置を決める" }));
  await vi.waitFor(() => expect(window.location.hash).toBe("#/setup/g1"));
  expect(body()).toEqual({ game: "b", path: fresh.path, playedOn: "", venue: "", copyFrom: "g1" });
});

test("貼った場所の引用符を外し、断られたら理由を出して入力を残す", async () => {
  const body = serve(() => reply({ error: "同じ名前の試合があります: 開幕戦" }, 400));
  render(<RegisterVideo />);
  await userEvent.type(screen.getByLabelText(/試合の名前/), "開幕戦");
  await userEvent.type(screen.getByLabelText(/場所を貼る/), '"D:\\c.mp4"');
  await userEvent.click(screen.getByRole("button", { name: "登録して位置を決める" }));
  expect((await screen.findByRole("alert")).textContent).toContain("同じ名前");
  expect(body()).toMatchObject({ game: "開幕戦", path: "D:\\c.mp4" });
  expect((screen.getByLabelText(/試合の名前/) as HTMLInputElement).value).toBe("開幕戦");
});

test("フォルダに使えない字は、名前の案から除く", () => {
  expect(nameFrom("C:\\a\\対 A#1.戦.MP4")).toBe("対 A 1.戦");
  expect(nameFrom("/x/.-b..mov")).toBe("b");
});
