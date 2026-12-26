import { render, screen } from "@testing-library/react";
import { vi } from "vitest";

import { EMPTY_INPUT } from "../../../../../shared/inputs";
import dashboard from "../../../../../shared/samples/dashboard.json";
import games from "../../../../../shared/samples/games.json";
import match from "../../../../../shared/samples/match.json";
import pitches from "../../../../../shared/samples/pitches.json";
import { motion } from "../../../test-data";
import { useRoute } from "../../../useRoute";
import { GameScreen } from ".";

/** 試験ごとに変えたい返事だけを返す。null なら、下の決まった返事になる */
export type Serve = (url: string, init?: RequestInit) => Response | null;

const [template] = pitches.pitches;
export const ids = match.rows.flatMap((r) => r.pitches.map((p) => p.id));

/** 6球とも結果まで入力した映像1本の試合。 */
export function offline(serve: Serve) {
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockReturnValue(undefined);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const own = serve(url, init);
    if (own) return own;
    if (url.endsWith("/motion")) return Response.json(motion);
    if (url.endsWith("/match")) return Response.json(match);
    if (url === "/api/jobs") return Response.json({ jobs: [] });
    if (url === "/api/games") return Response.json({ ...games, dashboard: { exists: true, stale: false } });
    if (url.endsWith("dashboard.json")) return Response.json(dashboard);
    if (url.endsWith("/pitches"))
      return Response.json({
        ...pitches,
        pitches: ids.map((id) => ({ ...template, id })),
        bounces: {},
        inputs: Object.fromEntries(ids.map((id) => [id, { ...EMPTY_INPUT, isPitch: true, outcome: "ball" }])),
      });
    throw new Error(`返事を決めていません: ${url}`);
  });
}

/** 本物のアプリと同じに、選んだ球を URL から受け取る */
function Page() {
  const route = useRoute();
  return "game" in route ? <GameScreen gameId={route.game} pitchId={route.pitch} fixing={route.fixing} /> : null;
}

export async function openScreen(hash: string) {
  window.location.hash = hash;
  render(<Page />);
  await screen.findByRole("region", { name: "入力" });
}
