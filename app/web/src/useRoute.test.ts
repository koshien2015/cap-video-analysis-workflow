import { expect, test } from "vitest";

import { capsHref, gameHref, parseRoute, registerHref, setupHref, summaryHref } from "./useRoute";

test.each([
  ["game", gameHref],
  ["setup", setupHref],
  ["summary", summaryHref],
] as const)("%s の場所は、記号や日本語があっても、選んだ球と一緒に行って戻れる", (page, href) => {
  expect(parseRoute(href("東大A/戦 1#", "pitch-0001"))).toEqual({ page, game: "東大A/戦 1#", pitch: "pitch-0001" });
  expect(parseRoute(href("g1"))).toEqual({ page, game: "g1", pitch: null });
});

test.each(["", "#/", "#/games", "#/unknown", "#/toString/x"])("知らない場所 %s は試合の一覧にする", (hash) => {
  expect(parseRoute(hash)).toEqual({ page: "games" });
});

test("前の版の入力と打席の場所は、試合の画面につなぐ", () => {
  expect(parseRoute("#/inputs/g1/pitch-0003")).toEqual({ page: "game", game: "g1", pitch: "pitch-0003" });
  expect(parseRoute("#/at-bats/g1/pitch-0003")).toEqual({ page: "game", game: "g1", pitch: "pitch-0003" });
  expect(parseRoute("#/games/g1/at-bat-12")).toEqual({ page: "game", game: "g1", pitch: null });
});

test("登録の場所も行って戻れる", () => {
  expect(parseRoute(registerHref())).toEqual({ page: "register", match: null });
  expect(parseRoute(registerHref("対 A"))).toEqual({ page: "register", match: "対 A" });
});

test("壊れた % でも止まらない", () => {
  expect(parseRoute("#/games/%E3")).toEqual({ page: "game", game: "%E3", pitch: null });
  expect(parseRoute("#/trends")).toEqual({ page: "trends" });
});

test("軌道の直しから始める場所は、試合の画面につなぐ", () => {
  expect(parseRoute(capsHref("戦 1"))).toEqual({ page: "game", game: "戦 1", pitch: null, fixing: true });
  expect(parseRoute("#/caps/g1/pitch-0003")).toEqual({ page: "game", game: "g1", pitch: "pitch-0003", fixing: true });
});
