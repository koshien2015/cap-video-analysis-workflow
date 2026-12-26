import path from "node:path";

import Database from "better-sqlite3";

import {
  EMPTY_INPUT,
  INPUTS_VERSION,
  sameInput,
  type Change,
  type PitchInput,
  type Sheet,
  type SheetPitch,
} from "../shared/inputs";

/** 保存しなかった理由。画面にそのまま見せてよい。 */
export class InputError extends Error {
  constructor(
    readonly status: 400 | 404 | 409,
    message: string,
  ) {
    super(message);
  }
}

const BUSY_MS = 5000;

interface Row {
  pitch_id: string;
  is_pitch: number | null;
  outcome: string | null;
  pitch_type: number | null;
  memo: string | null;
  kmh: number | null;
  release_frame: number | null;
  /** 捕球の直しの行があるか。行があって catch_frame が NULL なら「捕球なし」 */
  catch_fixed: number;
  catch_frame: number | null;
}

const READ = `
WITH ids AS (
  SELECT pitch_id FROM pitch_truth WHERE game_id = $game UNION SELECT pitch_id FROM pitch_results WHERE game_id = $game
  UNION SELECT pitch_id FROM pitch_speeds WHERE game_id = $game UNION SELECT pitch_id FROM release_fixes WHERE game_id = $game
  UNION SELECT pitch_id FROM catch_fixes WHERE game_id = $game
)
SELECT ids.pitch_id, t.is_pitch, r.outcome, r.pitch_type, r.memo, s.kmh, f.release_frame,
  c.pitch_id IS NOT NULL AS catch_fixed, c.catch_frame FROM ids
LEFT JOIN pitch_truth t ON t.game_id = $game AND t.pitch_id = ids.pitch_id
LEFT JOIN pitch_results r ON r.game_id = $game AND r.pitch_id = ids.pitch_id
LEFT JOIN pitch_speeds s ON s.game_id = $game AND s.pitch_id = ids.pitch_id
LEFT JOIN release_fixes f ON f.game_id = $game AND f.pitch_id = ids.pitch_id
LEFT JOIN catch_fixes c ON c.game_id = $game AND c.pitch_id = ids.pitch_id`;

const toInput = (row: Row): PitchInput => ({
  isPitch: row.is_pitch === null ? null : row.is_pitch === 1,
  outcome: row.outcome ?? "",
  pitchType: row.pitch_type,
  memo: row.memo ?? "",
  speed: row.kmh,
  release: row.release_frame,
  caught: row.catch_fixed ? (row.catch_frame ?? "none") : null,
});

/** 表を作るのは Python だけ。毎回開いて閉じ、コマンドの取り込みや版上げの邪魔をしない。 */
export function open<T>(workspace: string, work: (db: Database.Database) => T): T {
  const db = new Database(path.join(workspace, "inputs.sqlite"), { fileMustExist: true, timeout: BUSY_MS });
  try {
    if (db.pragma("user_version", { simple: true }) !== INPUTS_VERSION) {
      throw new InputError(409, "入力の保存先の版が合いません。アプリを終わらせて、開き直してください");
    }
    return work(db);
  } finally {
    db.close();
  }
}

function readAll(db: Database.Database, game: string): Record<string, PitchInput> {
  const rows = db.prepare<{ game: string }, Row>(READ).all({ game });
  return Object.fromEntries(rows.map((row) => [row.pitch_id, toInput(row)]));
}

export const readInputs = (workspace: string, game: string) => open(workspace, (db) => readAll(db, game));

/** 選択肢に無い値や、打ち間違いを保存しない。 */
export function checkInput(sheet: Sheet, pitch: SheetPitch, input: PitchInput): void {
  const [low, high] = sheet.speedKmh;
  if (input.outcome && !sheet.outcomes.some((o) => o.key === input.outcome)) {
    throw new InputError(400, "その結果は選べません");
  }
  if (input.pitchType !== null && input.pitchType >= sheet.pitchTypes.length) {
    throw new InputError(400, "その球種は選べません");
  }
  if (input.speed !== null && (input.speed < low || input.speed > high)) {
    throw new InputError(400, `球速は ${low}〜${high} km/h で入れてください`);
  }
  const outside = (frame: number) => frame < pitch.startFrame || frame >= pitch.endFrame;
  if (input.release !== null && outside(input.release)) {
    throw new InputError(400, "リリースのコマが、この球の区間の外にあります");
  }
  if (typeof input.caught === "number" && outside(input.caught)) {
    throw new InputError(400, "捕球のコマが、この球の区間の外にあります");
  }
}

function write(db: Database.Database, game: string, pitch: string, old: PitchInput, next: PitchInput): void {
  const run = (sql: string, ...values: (string | number | null)[]) => db.prepare(sql).run(game, pitch, ...values);
  // 変えた項目の表だけに書く。確認していない球に空の行を作ると、試合全体が「確認中」になり、分析から球が消える
  if (old.isPitch !== next.isPitch) {
    run(
      `INSERT INTO pitch_truth VALUES (?, ?, ?, '')
       ON CONFLICT (game_id, pitch_id) DO UPDATE SET is_pitch = excluded.is_pitch`,
      next.isPitch === null ? null : Number(next.isPitch),
    );
    run("DELETE FROM pitch_truth WHERE game_id = ? AND pitch_id = ? AND is_pitch IS NULL AND memo = ''");
  }
  if (old.outcome !== next.outcome || old.pitchType !== next.pitchType || old.memo !== next.memo) {
    run("INSERT OR REPLACE INTO pitch_results VALUES (?, ?, ?, ?, ?)", next.outcome, next.pitchType, next.memo);
  }
  if (old.speed !== next.speed) {
    if (next.speed === null) run("DELETE FROM pitch_speeds WHERE game_id = ? AND pitch_id = ?");
    else run("INSERT OR REPLACE INTO pitch_speeds VALUES (?, ?, ?)", next.speed);
  }
  if (old.release !== next.release) {
    if (next.release === null) run("DELETE FROM release_fixes WHERE game_id = ? AND pitch_id = ?");
    else run("INSERT OR REPLACE INTO release_fixes VALUES (?, ?, ?)", next.release);
  }
  if (old.caught !== next.caught) {
    if (next.caught === null) run("DELETE FROM catch_fixes WHERE game_id = ? AND pitch_id = ?");
    else run("INSERT OR REPLACE INTO catch_fixes VALUES (?, ?, ?)", next.caught === "none" ? null : next.caught);
  }
}

/** 1球を保存し、保存した後の内容を返す。 */
export function saveInput(workspace: string, game: string, pitch: string, change: Change): PitchInput {
  return open(workspace, (db) =>
    db
      .transaction(() => {
        const now = readAll(db, game)[pitch] ?? EMPTY_INPUT;
        if (!sameInput(now, change.before)) {
          throw new InputError(409, "この球は、ほかの画面かコマンドで先に変わっています。読み直してください");
        }
        write(db, game, pitch, now, change.after);
        return readAll(db, game)[pitch] ?? EMPTY_INPUT;
      })
      .immediate(),
  );
}
