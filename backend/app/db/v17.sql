CREATE TABLE IF NOT EXISTS cognitive_sessions (
 id INTEGER PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('candidates','calc_tree','intuition_vs_calc','eval_calibration')),
 fen TEXT NOT NULL, source_type TEXT NOT NULL CHECK(source_type IN ('game','master','puzzle','custom')),
 source_ref TEXT NOT NULL DEFAULT '', position_type TEXT NOT NULL DEFAULT 'general' CHECK(position_type IN ('tactics','positional','defense','endgame','general')),
 started_at TEXT NOT NULL, finished_at TEXT NOT NULL, spent_sec REAL NOT NULL CHECK(spent_sec>=0),
 confidence_pct INTEGER NOT NULL CHECK(confidence_pct BETWEEN 0 AND 100),
 user_payload_json TEXT NOT NULL, engine_eval_json TEXT NOT NULL, root_causes_json TEXT NOT NULL,
 score REAL NOT NULL CHECK(score BETWEEN 0 AND 100), is_success INTEGER NOT NULL CHECK(is_success IN (0,1))
);
CREATE INDEX IF NOT EXISTS cognitive_mode_finished ON cognitive_sessions(mode,finished_at);
CREATE INDEX IF NOT EXISTS cognitive_position_type ON cognitive_sessions(position_type);
CREATE TABLE IF NOT EXISTS cognitive_tasks (
 token TEXT PRIMARY KEY, mode TEXT NOT NULL, fen TEXT NOT NULL, source_type TEXT NOT NULL, source_ref TEXT NOT NULL,
 position_type TEXT NOT NULL, started_at TEXT NOT NULL, root_json TEXT NOT NULL, intuition_json TEXT,
 session_id INTEGER REFERENCES cognitive_sessions(id) ON DELETE CASCADE
);
PRAGMA user_version=17;
