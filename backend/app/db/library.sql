CREATE TABLE IF NOT EXISTS content_packs(
 name TEXT PRIMARY KEY,
 version INTEGER NOT NULL,
 loaded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS lib_puzzles(
 id INTEGER PRIMARY KEY,
 external_id TEXT NOT NULL UNIQUE,
 fen TEXT NOT NULL,
 line_uci TEXT NOT NULL,
 themes TEXT NOT NULL,
 rating INTEGER,
 source TEXT NOT NULL,
 prompt TEXT NOT NULL DEFAULT '',
 explanation TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS lib_puzzle_rating ON lib_puzzles(rating);
CREATE TABLE IF NOT EXISTS lib_puzzle_themes(
 puzzle_id INTEGER NOT NULL REFERENCES lib_puzzles ON DELETE CASCADE,
 theme TEXT NOT NULL,
 PRIMARY KEY(puzzle_id,theme)
);
CREATE INDEX IF NOT EXISTS lib_puzzle_theme ON lib_puzzle_themes(theme,puzzle_id);
CREATE TABLE IF NOT EXISTS endgame_lessons(
 id INTEGER PRIMARY KEY,
 slug TEXT NOT NULL UNIQUE,
 tier INTEGER NOT NULL,
 category TEXT NOT NULL,
 title TEXT NOT NULL,
 description TEXT NOT NULL,
 fen TEXT NOT NULL,
 side TEXT NOT NULL,
 goal TEXT NOT NULL,
 move_limit INTEGER NOT NULL,
 hint TEXT NOT NULL,
 ideal_plan_md TEXT NOT NULL,
 target_wins INTEGER NOT NULL DEFAULT 3
);
CREATE INDEX IF NOT EXISTS endgame_category ON endgame_lessons(category,tier);
CREATE TABLE IF NOT EXISTS exchange_drills(
 id INTEGER PRIMARY KEY,
 slug TEXT NOT NULL UNIQUE,
 fen TEXT NOT NULL,
 side TEXT NOT NULL,
 candidate_move_uci TEXT NOT NULL,
 candidate_move_san TEXT NOT NULL,
 should_exchange INTEGER NOT NULL,
 best_moves_uci TEXT NOT NULL,
 explanation_md TEXT NOT NULL,
 themes TEXT NOT NULL,
 source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS blunder_drills(
 id INTEGER PRIMARY KEY,
 slug TEXT NOT NULL UNIQUE,
 fen TEXT NOT NULL,
 side TEXT NOT NULL,
 candidates_json TEXT NOT NULL,
 safe_move_uci TEXT NOT NULL,
 trap_explanations_json TEXT NOT NULL,
 source TEXT NOT NULL,
 source_game_id INTEGER
);
CREATE TABLE IF NOT EXISTS prophylaxis_drills(
 id INTEGER PRIMARY KEY,
 slug TEXT NOT NULL UNIQUE,
 fen TEXT NOT NULL,
 side TEXT NOT NULL,
 threat_uci TEXT NOT NULL,
 threat_san TEXT NOT NULL,
 threat_explanation TEXT NOT NULL,
 defense_moves_uci TEXT NOT NULL,
 defense_explanation TEXT NOT NULL,
 source TEXT NOT NULL,
 source_game_id INTEGER
);
CREATE TABLE IF NOT EXISTS master_games(
 id INTEGER PRIMARY KEY,
 slug TEXT NOT NULL UNIQUE,
 collection TEXT NOT NULL,
 title TEXT NOT NULL,
 white TEXT NOT NULL,
 black TEXT NOT NULL,
 year INTEGER,
 side TEXT NOT NULL,
 opening TEXT NOT NULL,
 eco TEXT NOT NULL,
 summary_md TEXT NOT NULL,
 pgn TEXT NOT NULL,
 stops_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sparring_tabiyas(
 id INTEGER PRIMARY KEY,
 slug TEXT NOT NULL UNIQUE,
 category TEXT NOT NULL,
 title TEXT NOT NULL,
 side TEXT NOT NULL,
 fen TEXT NOT NULL,
 idea_md TEXT NOT NULL,
 stop_rules_json TEXT NOT NULL,
 default_elo INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluation_drills(
 id INTEGER PRIMARY KEY,
 slug TEXT NOT NULL UNIQUE,
 fen TEXT NOT NULL,
 side TEXT NOT NULL,
 factors_json TEXT NOT NULL,
 explanation TEXT NOT NULL,
 source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lichess_downloads(
 id TEXT PRIMARY KEY,
 status TEXT NOT NULL,
 params_json TEXT NOT NULL,
 processed INTEGER NOT NULL DEFAULT 0,
 inserted INTEGER NOT NULL DEFAULT 0,
 skipped INTEGER NOT NULL DEFAULT 0,
 theme_counts_json TEXT NOT NULL DEFAULT '{}',
 error TEXT NOT NULL DEFAULT '',
 created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=2;
