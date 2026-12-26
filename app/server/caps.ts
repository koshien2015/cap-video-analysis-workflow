import type Database from "better-sqlite3";

import { samePoints, type CapChange, type CapPitch, type CapPoint } from "../shared/caps";
import { InputError, open } from "./inputs";

interface Row {
  pitch_id: string;
  frame_index: number;
  x: number;
  y: number;
  bounced: number;
}

function readAll(db: Database.Database, game: string): Record<string, CapPoint[]> {
  const found: Record<string, CapPoint[]> = {};
  const rows = db.prepare<[string], Row>("SELECT * FROM cap_points WHERE game_id = ? ORDER BY pitch_id, frame_index");
  for (const { pitch_id, frame_index, x, y, bounced } of rows.all(game)) {
    (found[pitch_id] ??= []).push({ frame: frame_index, x, y, bounced: bounced === 1 });
  }
  return found;
}

/** 人が読んだ軌道で、床に着いた最初のコマ */
export const readBounces = (workspace: string, game: string): Record<string, number> =>
  open(workspace, (db) =>
    Object.fromEntries(
      db
        .prepare<[string], { pitch_id: string; frame: number }>(
          "SELECT pitch_id, min(frame_index) AS frame FROM cap_points WHERE game_id = ? AND bounced = 1 GROUP BY pitch_id",
        )
        .all(game)
        .map((row) => [row.pitch_id, row.frame]),
    ),
  );

export const readCaps = (workspace: string, game: string) => open(workspace, (db) => readAll(db, game));

/** 1球の読み取りを置き換え、保存した後の内容を返す。空にすると、モデルの位置に戻る。 */
export function saveCaps(workspace: string, game: string, pitch: CapPitch, { before, after }: CapChange): CapPoint[] {
  // 画像が無くても、前に CSV で入れたコマはそのまま残せる
  const known = new Set([...pitch.frames, ...before.map((p) => p.frame), ...pitch.auto.map((p) => p.frame)]);
  if (after.some((p) => !known.has(p.frame))) throw new InputError(400, "この球の画像に無いコマです");
  return open(workspace, (db) =>
    db
      .transaction(() => {
        if (!samePoints(readAll(db, game)[pitch.id] ?? [], before)) {
          throw new InputError(409, "この球は、ほかの画面かコマンドで先に変わっています。読み直してください");
        }
        db.prepare("DELETE FROM cap_points WHERE game_id = ? AND pitch_id = ?").run(game, pitch.id);
        const add = db.prepare("INSERT INTO cap_points VALUES (?, ?, ?, ?, ?, ?)");
        for (const p of after) add.run(game, pitch.id, p.frame, p.x, p.y, Number(p.bounced));
        return readAll(db, game)[pitch.id] ?? [];
      })
      .immediate(),
  );
}
