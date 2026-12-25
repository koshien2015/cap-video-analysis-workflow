// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";

import { dashboard } from "../../../test-data";
import { Trends } from ".";

afterEach(cleanup);

const section = (name: RegExp) => within(screen.getByRole("heading", { name }).closest("section") as HTMLElement);

test("投手を全員くらべ、名前を押すとその投手に替わる", async () => {
  render(<Trends data={dashboard} />);
  const compare = section(/投手くらべ/);
  expect(compare.getAllByRole("row")).toHaveLength(dashboard.pitchers.length + 1);
  expect(screen.getByLabelText<HTMLSelectElement>("投手").value).toBe("yamada");
  await userEvent.click(compare.getByRole("button", { name: "相手" }));
  expect(screen.getByLabelText<HTMLSelectElement>("投手").value).not.toBe("yamada");
  expect(section(/フォームとボールの関係/).getByText(/^相手/)).toBeTruthy();
});

test("球数が足りない関係は、相関を出さない", () => {
  render(<Trends data={dashboard} />);
  const relations = section(/フォームとボールの関係/);
  expect(relations.getAllByText("– 球数が足りない")).toHaveLength(dashboard.metrics.length);
  expect(relations.queryByText(/偶然の確率/)).toBeNull();
});

test("関係がありそうな数値を上に出す", () => {
  const [pitcher, ...rest] = dashboard.pitchers;
  if (!pitcher) throw new Error("見本に投手がいません");
  const relations = pitcher.relations.map((r, i) =>
    i === 2
      ? {
          ...r,
          verdict: "related" as const,
          count: 40,
          r: -0.4,
          p: 0.0004,
          games: { g1: [-0.4, 40] as [number, number] },
        }
      : r,
  );
  render(<Trends data={{ ...dashboard, pitchers: [{ ...pitcher, relations }, ...rest] }} />);
  const [, top] = section(/フォームとボールの関係/).getAllByRole("row");
  expect(top?.textContent).toContain("● 関係がありそう");
  expect(top?.textContent).toContain("−0.40");
  expect(top?.textContent).toContain("0.1%未満");
});
