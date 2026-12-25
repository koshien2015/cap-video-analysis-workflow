import { useSyncExternalStore } from "react";

export type Route = "games" | "analysis";

function subscribe(notify: () => void) {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
}

const read = (): Route => (window.location.hash === "#/analysis" ? "analysis" : "games");

export const useRoute = () => useSyncExternalStore(subscribe, read);
