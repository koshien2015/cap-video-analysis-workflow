// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import type { Flight } from "../../../../shared/analysis";
import { placeAt } from "../../lib/course";
import { FlightViewer } from "./FlightViewer";

const path: Flight["path"] = [
  [0.1, 0, -6, 1.4],
  [0.3, 0.2, -3, 1.2],
  [0.5, 0.4, 0, 0.8],
];
const ball = (key: string, patch: Partial<Flight> = {}) => ({
  key,
  color: "#338ced",
  flight: { path, arrival: 0.5, timed: true, release: [0.3, -8.22, 1.5], ...patch } satisfies Flight,
});
const picture = () => screen.getByRole("img", { name: /3D/ });
const shape = (name: string) => [...picture().querySelectorAll(`[data-part="${name}"]`)];
const button = (name: string) => screen.getByRole("button", { name });

afterEach(cleanup);

test("コマの間の位置を補い、見えていない時刻には出さない", () => {
  expect(placeAt(path, 0.2)).toEqual([0.1, -4.5, 1.3].map((v) => expect.closeTo(v, 5)));
  expect(placeAt(path, 0.5)).toEqual([0.4, 0, 0.8]);
  expect(placeAt(path, 0.05)).toBeNull();
  expect(placeAt(path, 0.6)).toBeNull();
});

test("選んだ球を最後に描き、手元の見えていない所は点線でつなぐ", () => {
  render(<FlightViewer flights={[ball("b"), ball("a", { release: null })]} selected="b" zone={[0.5, 1]} />);
  expect(shape("path").map((p) => p.getAttribute("data-key"))).toEqual(["a", "b"]);
  expect(shape("unseen").map((p) => p.getAttribute("data-key"))).toEqual(["b"]);
  expect(shape("zone").length).toBeGreaterThan(0);
});

test("ボタンで視点を切り替え、ドラッグで回す", () => {
  render(<FlightViewer flights={[ball("a")]} selected="a" zone={null} />);
  const drawn = () => shape("path")[0]?.getAttribute("d");
  const first = drawn();
  fireEvent.click(button("捕手から"));
  const behind = drawn();
  expect(behind).not.toBe(first);
  expect(button("捕手から").getAttribute("aria-pressed")).toBe("true");
  fireEvent.pointerDown(picture(), { pointerId: 1, clientX: 100, clientY: 100, button: 0 });
  fireEvent.pointerMove(picture(), { pointerId: 1, clientX: 160, clientY: 110 });
  fireEvent.pointerUp(picture(), { pointerId: 1 });
  const turned = drawn();
  expect(turned).not.toBe(behind);
  expect(button("捕手から").getAttribute("aria-pressed")).toBe("false");
  fireEvent.pointerMove(picture(), { pointerId: 1, clientX: 300, clientY: 110 });
  expect(drawn()).toBe(turned); // 離した後は回らない
});

test("近づけたり離したりできる", () => {
  render(<FlightViewer flights={[ball("a")]} selected="a" zone={null} />);
  const drawn = () => shape("path")[0]?.getAttribute("d");
  const first = drawn();
  fireEvent.click(button("近づける"));
  expect(drawn()).not.toBe(first);
  fireEvent.click(button("離す"));
  expect(drawn()).toBe(first);
});

test("映像の時刻の位置に、キャップと床の影を出す", () => {
  const { rerender } = render(<FlightViewer flights={[ball("a")]} selected="a" zone={null} t={0.2} />);
  expect(shape("cap")).toHaveLength(1);
  expect(shape("cap-shadow")).toHaveLength(1);
  rerender(<FlightViewer flights={[ball("a")]} selected="a" zone={null} t={0.9} />);
  expect(shape("cap")).toHaveLength(0);
});

test("球ごとの速さか、決めた時刻の目安かを書き分ける", () => {
  const { rerender } = render(<FlightViewer flights={[ball("a")]} selected="a" zone={null} />);
  expect(screen.getByText(/捕球のコマから/)).toBeTruthy();
  rerender(<FlightViewer flights={[ball("a", { timed: false })]} selected="a" zone={null} />);
  expect(screen.getByText(/目安/).textContent).toContain("0.50秒");
  rerender(<FlightViewer flights={[ball("b")]} selected="a" zone={null} />);
  expect(screen.getByText(/この球の軌道は/)).toBeTruthy();
});
