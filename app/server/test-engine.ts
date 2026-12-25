import type { Engine } from "./engine";

const unused = () => Promise.reject(new Error("この試験では使わない"));

/** 要る命令だけを差し替えて使う、偽の解析エンジン。 */
export const fakeEngine = (patch: Partial<Engine>): Engine => ({
  games: unused,
  saveMatch: unused,
  pitches: unused,
  buildDashboard: unused,
  videos: unused,
  register: unused,
  relocate: unused,
  settings: unused,
  saveSettings: unused,
  analyze: unused,
  match: unused,
  atBats: unused,
  fixAtBats: unused,
  link: unused,
  unlink: unused,
  caps: unused,
  trackCaps: unused,
  frame: unused,
  ...patch,
});
