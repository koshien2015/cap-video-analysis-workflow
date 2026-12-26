CREATE TABLE at_bat_fixes (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, book_order INTEGER, PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE cap_points (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, frame_index INTEGER NOT NULL, x REAL NOT NULL, y REAL NOT NULL,
  bounced INTEGER NOT NULL, PRIMARY KEY (game_id, pitch_id, frame_index)
);
CREATE TABLE catch_fixes (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, catch_frame INTEGER, PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE imports (
  game_id TEXT NOT NULL, name TEXT NOT NULL, file_hash TEXT NOT NULL, rows_hash TEXT NOT NULL, imported_at TEXT NOT NULL,
  PRIMARY KEY (game_id, name)
);
CREATE TABLE match_videos (
  game_id TEXT PRIMARY KEY, match_id INTEGER NOT NULL REFERENCES matches, position INTEGER NOT NULL
);
CREATE TABLE matches (match_id INTEGER PRIMARY KEY, name TEXT NOT NULL, played_on TEXT NOT NULL, venue TEXT NOT NULL);
CREATE TABLE pitch_results (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, outcome TEXT NOT NULL, pitch_type INTEGER, memo TEXT NOT NULL,
  PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE pitch_speeds (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, kmh REAL NOT NULL, PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE pitch_truth (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, is_pitch INTEGER, memo TEXT NOT NULL, PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE release_fixes (
  game_id TEXT NOT NULL, pitch_id TEXT NOT NULL, release_frame INTEGER NOT NULL, PRIMARY KEY (game_id, pitch_id)
);
CREATE TABLE scorebook_games (scorebook_id TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at TEXT NOT NULL);
CREATE TABLE scorebook_links (
  game_id TEXT NOT NULL, from_pitch TEXT NOT NULL, scorebook_id TEXT NOT NULL REFERENCES scorebook_games, half TEXT NOT NULL,
  inning INTEGER NOT NULL, PRIMARY KEY (game_id, from_pitch)
);
CREATE TABLE videos (
  game_id TEXT PRIMARY KEY, path TEXT NOT NULL, video_id TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
  duration_sec REAL NOT NULL
);
PRAGMA user_version = 7;
