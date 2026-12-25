import { expect, test } from "vitest";

import { atBatHref, atBatsHref, capsHref, gameHref, inputHref, parseRoute, registerHref, setupHref } from "./useRoute";

test("試合の名前に記号や日本語があっても、行って戻れる", () => {
  expect(parseRoute(gameHref("東大A/戦 1#", "pitch-0001"))).toEqual({
    page: "game",
    game: "東大A/戦 1#",
    pitch: "pitch-0001",
    atBat: null,
  });
  expect(parseRoute(gameHref("g1"))).toEqual({ page: "game", game: "g1", pitch: null, atBat: null });
});

test.each(["", "#/", "#/games", "#/unknown"])("知らない場所 %s は試合の一覧にする", (hash) => {
  expect(parseRoute(hash)).toEqual({ page: "games" });
});

test("入力の画面の場所も行って戻れる", () => {
  expect(parseRoute(inputHref("試合 1/2", "pitch-0003"))).toEqual({
    page: "inputs",
    game: "試合 1/2",
    pitch: "pitch-0003",
  });
  expect(parseRoute(inputHref("g1"))).toEqual({ page: "inputs", game: "g1", pitch: null });
});

test("登録と設定の場所も行って戻れる", () => {
  expect(parseRoute(registerHref())).toEqual({ page: "register", match: null });
  expect(parseRoute(registerHref("対 A"))).toEqual({ page: "register", match: "対 A" });
  expect(parseRoute(setupHref("試合 1/2"))).toEqual({ page: "setup", game: "試合 1/2" });
});

test("打席の場所も行って戻れる", () => {
  expect(parseRoute(atBatHref("g1", 12))).toEqual({ page: "game", game: "g1", pitch: null, atBat: 12 });
});

test("壊れた % でも止まらない", () => {
  expect(parseRoute("#/games/%E3")).toEqual({ page: "game", game: "%E3", pitch: null, atBat: null });
  expect(parseRoute("#/trends")).toEqual({ page: "trends" });
});

test("打席とキャップの画面を開く", () => {
  expect(parseRoute(atBatsHref("試合 1"))).toEqual({ page: "atBats", game: "試合 1" });
  expect(parseRoute(capsHref("g1", "pitch-0002"))).toEqual({ page: "caps", game: "g1", pitch: "pitch-0002" });
  expect(parseRoute(capsHref("g1"))).toEqual({ page: "caps", game: "g1", pitch: null });
});
