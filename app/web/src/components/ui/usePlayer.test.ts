// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { frameAt } from "./PoseStage";
import { usePlayer } from "./usePlayer";

beforeEach(() => void vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"] }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

test("リリースから再生すると始めへ戻り、半分の速さで進み、終わりで止まる", () => {
  const { result } = renderHook(() => usePlayer({ from: -1, to: 0.6 }));
  act(() => result.current.toggle());
  act(() => void vi.advanceTimersByTime(1000));
  expect(result.current.t).toBeCloseTo(-0.5, 1);
  act(() => void vi.advanceTimersByTime(5000));
  expect([result.current.t, result.current.playing]).toEqual([0.6, false]);
});

test("動画があれば、動画の時刻に合わせる", () => {
  const film = document.createElement("video");
  Object.defineProperty(film, "readyState", { value: 4 });
  film.play = vi.fn(async () => undefined);
  film.pause = vi.fn();
  const video = { current: film };
  const { result } = renderHook(() => usePlayer({ from: -1, to: 0.6, video, clipSec: 2 }));
  act(() => result.current.toggle());
  expect(film.currentTime).toBe(1);
  film.currentTime = 1.7;
  act(() => void vi.advanceTimersByTime(20));
  expect(result.current.t).toBeCloseTo(-0.3);
  act(() => result.current.seek(0.2));
  expect(film.currentTime).toBeCloseTo(2.2);
  expect([result.current.playing, result.current.t]).toEqual([false, 0.2]);
  expect(film.pause).toHaveBeenCalled();
});

test("離れた時刻の骨格は出さない", () => {
  const frames = [[0, []], [0.033, []]] as Parameters<typeof frameAt>[0]; // prettier-ignore
  expect(frameAt(frames, 0.03)?.[0]).toBe(0.033);
  expect(frameAt(frames, 0.5)).toBeNull();
});
