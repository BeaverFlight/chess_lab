CREATE TABLE IF NOT EXISTS master_style_game_cache (
 game_id INTEGER NOT NULL REFERENCES master_games(id) ON DELETE CASCADE,
 analysis_key TEXT NOT NULL, choices_json TEXT NOT NULL, checked_positions INTEGER NOT NULL,
 total_positions INTEGER NOT NULL, PRIMARY KEY(game_id,analysis_key)
);
PRAGMA user_version=4;
