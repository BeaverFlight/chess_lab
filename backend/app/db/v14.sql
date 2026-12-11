CREATE TABLE IF NOT EXISTS position_index (
 id INTEGER PRIMARY KEY, pos_key TEXT NOT NULL UNIQUE, fen_sample TEXT NOT NULL,
 phase TEXT NOT NULL, pawn_structure TEXT NOT NULL, material_bucket TEXT NOT NULL,
 feature_version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS position_index_structure ON position_index(phase,pawn_structure,material_bucket);
CREATE INDEX IF NOT EXISTS position_index_pawns ON position_index(pawn_structure,material_bucket);
CREATE TABLE IF NOT EXISTS position_occurrences (
 id INTEGER PRIMARY KEY, position_id INTEGER NOT NULL REFERENCES position_index(id) ON DELETE CASCADE,
 source_type TEXT NOT NULL, source_id INTEGER NOT NULL, ply INTEGER NOT NULL DEFAULT 0,
 side TEXT NOT NULL DEFAULT 'white', extra_json TEXT NOT NULL DEFAULT '{}',
 UNIQUE(position_id,source_type,source_id,ply)
);
CREATE INDEX IF NOT EXISTS occurrence_position ON position_occurrences(position_id);
CREATE INDEX IF NOT EXISTS occurrence_source ON position_occurrences(source_type,source_id);
CREATE TABLE IF NOT EXISTS position_features (
 position_id INTEGER PRIMARY KEY REFERENCES position_index(id) ON DELETE CASCADE,
 feature_version INTEGER NOT NULL, features_json TEXT NOT NULL, white_scores_json TEXT NOT NULL,
 black_scores_json TEXT NOT NULL, vector_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS position_tags (
 position_id INTEGER NOT NULL REFERENCES position_index(id) ON DELETE CASCADE,
 tag TEXT NOT NULL, side TEXT NOT NULL, PRIMARY KEY(position_id,tag,side)
);
CREATE INDEX IF NOT EXISTS position_tag_lookup ON position_tags(tag,side,position_id);
CREATE TABLE IF NOT EXISTS positional_findings (
 id INTEGER PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
 ply INTEGER NOT NULL, side TEXT NOT NULL, detector_id TEXT NOT NULL, title TEXT NOT NULL,
 severity REAL NOT NULL, eval_diff_cp INTEGER NOT NULL, alt_move_uci TEXT NOT NULL,
 alt_move_san TEXT NOT NULL, evidence_json TEXT NOT NULL, feature_version INTEGER NOT NULL,
 UNIQUE(game_id,ply,detector_id),
 FOREIGN KEY(game_id,ply) REFERENCES moves(game_id,ply) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS positional_game ON positional_findings(game_id,ply);
CREATE INDEX IF NOT EXISTS positional_detector ON positional_findings(detector_id,side);
CREATE TABLE IF NOT EXISTS textbook_chapters (
 id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, title TEXT NOT NULL, topic_key TEXT NOT NULL,
 auto_generated INTEGER NOT NULL DEFAULT 1, summary_md TEXT NOT NULL, sections_json TEXT NOT NULL,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS atlas_source_state (
 source_type TEXT NOT NULL, source_id INTEGER NOT NULL, fingerprint TEXT NOT NULL,
 feature_version INTEGER NOT NULL, PRIMARY KEY(source_type,source_id)
);
PRAGMA user_version=14;
