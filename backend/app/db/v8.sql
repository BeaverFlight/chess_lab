CREATE TABLE IF NOT EXISTS own_exchange_drills(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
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
CREATE TABLE IF NOT EXISTS own_blunder_drills(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 slug TEXT NOT NULL UNIQUE,
 fen TEXT NOT NULL,
 side TEXT NOT NULL,
 candidates_json TEXT NOT NULL,
 safe_move_uci TEXT NOT NULL,
 trap_explanations_json TEXT NOT NULL,
 source TEXT NOT NULL,
 source_game_id INTEGER
);
CREATE TABLE IF NOT EXISTS own_prophylaxis_drills(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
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
CREATE TABLE IF NOT EXISTS own_endgame_lessons(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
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
PRAGMA user_version=8;
