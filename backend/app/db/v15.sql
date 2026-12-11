CREATE TABLE IF NOT EXISTS move_style_features (
 game_id INTEGER NOT NULL, ply INTEGER NOT NULL, side TEXT NOT NULL,
 is_choice_point INTEGER NOT NULL DEFAULT 0, alt_count INTEGER NOT NULL DEFAULT 0,
 tactical_vs_positional REAL CHECK(tactical_vs_positional BETWEEN -1 AND 1),
 risk_vs_cautious REAL CHECK(risk_vs_cautious BETWEEN -1 AND 1),
 initiative_vs_reactive REAL CHECK(initiative_vs_reactive BETWEEN -1 AND 1),
 open_vs_closed REAL CHECK(open_vs_closed BETWEEN -1 AND 1),
 complicating_vs_simplifying REAL CHECK(complicating_vs_simplifying BETWEEN -1 AND 1),
 attack_vs_defense REAL CHECK(attack_vs_defense BETWEEN -1 AND 1),
 dynamic_vs_static REAL CHECK(dynamic_vs_static BETWEEN -1 AND 1),
 initiative_vs_material REAL CHECK(initiative_vs_material BETWEEN -1 AND 1),
 flank_vs_central REAL CHECK(flank_vs_central BETWEEN -1 AND 1),
 maneuver_vs_direct REAL CHECK(maneuver_vs_direct BETWEEN -1 AND 1),
 macro_type TEXT, move_effectiveness REAL, opportunity_json TEXT NOT NULL DEFAULT '{}',
 PRIMARY KEY(game_id,ply), FOREIGN KEY(game_id,ply) REFERENCES moves(game_id,ply) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS dna_choice ON move_style_features(is_choice_point,game_id);
CREATE TABLE IF NOT EXISTS style_snapshots (
 id INTEGER PRIMARY KEY, period_key TEXT NOT NULL, filter_hash TEXT NOT NULL, n_games INTEGER NOT NULL,
 n_choice_points INTEGER NOT NULL, dimensions_json TEXT NOT NULL, preference_vs_eff_json TEXT NOT NULL,
 master_similarity_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(period_key,filter_hash)
);
CREATE TABLE IF NOT EXISTS practical_game_metrics (
 game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
 created_critical_count INTEGER NOT NULL, user_move_count INTEGER NOT NULL,
 opp_blunders_after_pressure INTEGER NOT NULL, pressure_opportunities INTEGER NOT NULL,
 forced_response_rate REAL, initiative_streak_max INTEGER NOT NULL,
 defensive_resistance_acc REAL, defensive_moves_count INTEGER NOT NULL,
 was_losing INTEGER NOT NULL, comeback_achieved INTEGER NOT NULL,
 was_winning INTEGER NOT NULL, conversion_clean INTEGER NOT NULL,
 avg_position_complexity REAL, opp_elo_norm_factor REAL NOT NULL,
 details_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dna_source_state (
 game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
 fingerprint TEXT NOT NULL, username TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS dna_cache_position ON eval_cache_v2(position_key,depth,multipv);
ALTER TABLE sparring_runs ADD COLUMN bot_kind TEXT NOT NULL DEFAULT 'stockfish';
PRAGMA user_version=15;
