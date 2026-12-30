// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import type { Flight } from "../../../../shared/analysis";
import { placeAt } from "../../lib/course";
import { FlightChart } from "./FlightChart";

const path: Flight["path"] = [
  [0.1, 0, -6, 1.4],
  [0.3, 0.2, -3, 1.2],
  [0.5, 0.4, 0, 0.8],
];
const flight = (timed: boolean): Flight => ({ path, arrival: 0.5, timed });

afterEach(cleanup);

test("コマの間の位置を補い、見えていない時刻には出さない", () => {
  expect(placeAt(path, 0.2)).toEqual([0.1, -4.5, 1.3].map((v) => expect.closeTo(v, 5)));
  expect(placeAt(path, 0.5)).toEqual([0.4, 0, 0.8]);
  expect(placeAt(path, 0.05)).toBeNull();
  expect(placeAt(path, 0.6)).toBeNull();
});

test("横と上から見た図に、選んだ球を濃く描く", () => {
  render(<FlightChart flights={[{ key: "a", flight: flight(true) }, { key: "b", flight: flight(true) }]} selected="b" zone={[0.5, 1]} />); // prettier-ignore
  for (const name of ["横から", "上から"]) {
    const view = screen.getByRole("img", { name: new RegExp(name) });
    expect(view.querySelectorAll("polyline")).toHaveLength(2);
    expect(view.querySelectorAll("polyline")[1]?.getAttribute("class")).not.toBe(
      view.querySelectorAll("polyline")[0]?.getAttribute("class"),
    );
  }
});

test("上から見た図では、投手から見て右を下に描く", () => {
  render(<FlightChart flights={[{ key: "a", flight: flight(true) }]} selected="a" zone={null} />);
  const line = screen.getByRole("img", { name: /上から/ }).querySelector("polyline");
  const ys = (line?.getAttribute("points") ?? "").split(" ").map((p) => Number(p.split(",")[1]));
  expect(ys[2]).toBeGreaterThan(ys[0] ?? Infinity);
});

test("映像の時刻の位置に印を出す", () => {
  const { rerender } = render(<FlightChart flights={[{ key: "a", flight: flight(true) }]} selected="a" zone={null} t={0.2} />); // prettier-ignore
  const side = () => screen.getByRole("img", { name: /横から/ }).querySelectorAll("circle");
  expect(side()).toHaveLength(1);
  rerender(<FlightChart flights={[{ key: "a", flight: flight(true) }]} selected="a" zone={null} t={0.9} />);
  expect(side()).toHaveLength(0);
});

test("球ごとの速さか、決めた時刻の目安かを書き分ける", () => {
  const { rerender } = render(<FlightChart flights={[{ key: "a", flight: flight(true) }]} selected="a" zone={null} />);
  const box = () => within(screen.getByRole("group", { name: "横と上から見た軌道（推定）" }));
  expect(box().getByText(/捕球のコマから/)).toBeTruthy();
  rerender(<FlightChart flights={[{ key: "a", flight: flight(false) }]} selected="a" zone={null} />);
  expect(box().getByText(/目安/).textContent).toContain("0.50秒");
  rerender(<FlightChart flights={[]} selected="a" zone={null} />);
  expect(box().getByText(/この球の軌道は/)).toBeTruthy();
});
