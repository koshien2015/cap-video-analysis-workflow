// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Motion } from "../../../../shared/motion";
import { motion as sample } from "../../test-data";
import { Film } from "./Film";

let motion: Motion | null;

beforeEach(() => {
  motion = sample;
  localStorage.clear();
  vi.stubGlobal("fetch", async () =>
    motion ? Response.json(motion) : Response.json({ error: "この球の骨格がありません" }, { status: 404 }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(HTMLVideoElement.prototype, "requestVideoFrameCallback");
  Reflect.deleteProperty(HTMLVideoElement.prototype, "cancelVideoFrameCallback");
});

const check = (name: RegExp) => screen.getByRole<HTMLInputElement>("checkbox", { name });
async function open([width, height] = [960, 540]) {
  const { container } = render(<Film game="g1" pitch="pitch-0001" />);
  const film = screen.getByLabelText<HTMLVideoElement>("pitch-0001 の映像");
  Object.defineProperties(film, { videoWidth: { value: width }, videoHeight: { value: height } });
  fireEvent.loadedMetadata(film);
  await screen.findByRole("checkbox", { name: /骨格/ });
  await act(async () => undefined);
  const svg = () => container.querySelector("svg");
  const show = (sec: number) => {
    film.currentTime = sec;
    fireEvent(film, new Event("seeked"));
  };
  return { film, svg, show, count: (name: string) => container.querySelectorAll(`svg ${name}`).length };
}

test("映っているコマの骨格と、そこまでの軌道を重ねる", async () => {
  const { svg, show, count } = await open();
  expect(svg()).toBeNull(); // 映る前は、どのコマか分からない
  show(0);
  expect([svg()?.getAttribute("viewBox"), svg()?.getAttribute("data-frame")]).toEqual(["0 0 960 540", "100"]);
  expect(count("circle")).toBe(17 * 2 + 1);
  show(1.5 / 30);
  expect(svg()?.getAttribute("data-frame")).toBe("101");
  expect(count("circle")).toBe(17 + 2); // 打者は写っていない
  show(9);
  expect(svg()?.getAttribute("data-frame")).toBe("102"); // 終わりを越えない
});

test("縦の映像は、映像の形のまま画面の高さに収め、重ねる線の太さは横と同じにする", async () => {
  const wide = await open();
  wide.show(0);
  const width = wide.svg()?.querySelector("g")?.getAttribute("stroke-width");
  expect(wide.film.parentElement?.style.getPropertyValue("--ratio")).toBe("");
  cleanup();
  const tall = await open([540, 960]);
  tall.show(0);
  expect(tall.film.parentElement?.style.getPropertyValue("--ratio")).toBe("0.5625");
  expect(tall.film.parentElement?.hasAttribute("data-tall")).toBe(true);
  expect(tall.svg()?.getAttribute("viewBox")).toBe("0 0 540 960");
  expect(tall.svg()?.querySelector("g")?.getAttribute("stroke-width")).toBe(width);
});

test("コマの時刻をもらえるブラウザでは、それを使う", async () => {
  let shown: VideoFrameRequestCallback = () => undefined;
  const cancel = vi.fn();
  Object.assign(HTMLVideoElement.prototype, {
    requestVideoFrameCallback: (call: VideoFrameRequestCallback) => ((shown = call), 7),
    cancelVideoFrameCallback: cancel,
  });
  const { svg } = await open();
  act(() => shown(0, { mediaTime: 2 / 30 } as VideoFrameCallbackMetadata));
  expect(svg()?.getAttribute("data-frame")).toBe("102");
  cleanup();
  expect(cancel).toHaveBeenCalledWith(7);
});

test("骨格が届く前に映っていた映像にも、動かす前から重ねる", async () => {
  Object.defineProperty(HTMLMediaElement.prototype, "readyState", { value: 2, configurable: true });
  try {
    const { svg } = await open();
    expect(svg()?.getAttribute("data-frame")).toBe("100");
  } finally {
    Reflect.deleteProperty(HTMLMediaElement.prototype, "readyState");
  }
});

test("骨格と軌道は別々に消せて、次に開いたときも同じにする", async () => {
  const first = await open();
  first.show(0);
  await userEvent.click(check(/骨格/));
  expect(first.count("circle")).toBe(1);
  await userEvent.click(check(/軌道（モデル）/));
  expect(first.count("circle")).toBe(0);
  cleanup();
  await open();
  expect([check(/骨格/).checked, check(/軌道/).checked]).toEqual([false, false]);
});

test("骨格を描き込んだ前の動画には骨格を重ねず、消せるようにする方法を示す", async () => {
  motion = { ...sample, burned: true };
  const { show, count } = await open();
  show(0);
  expect(check(/骨格/).disabled).toBe(true);
  expect(count("circle")).toBe(1); // 軌道だけ
  expect(screen.getByRole("link", { name: "撮影範囲の画面" }).getAttribute("href")).toBe("#/setup/g1");
});

test("軌道がまだ無い球や、骨格を読めない球でも、映像は見られる", async () => {
  motion = { ...sample, cap: [], capFrom: null };
  await open();
  expect([check(/骨格/).disabled, check(/軌道/).disabled]).toEqual([false, true]);
  cleanup();
  motion = null;
  await open();
  expect(screen.getByText(/この球の骨格がありません/)).toBeTruthy();
  expect(screen.getByLabelText("pitch-0001 の映像")).toBeTruthy();
});
