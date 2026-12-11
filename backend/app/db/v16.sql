CREATE TABLE IF NOT EXISTS skills (
 id TEXT PRIMARY KEY, parent_id TEXT REFERENCES skills(id), category TEXT NOT NULL CHECK(category IN ('tactics','strategy','calculation','endgame','opening','practical')),
 name_ru TEXT NOT NULL, description_ru TEXT NOT NULL, sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS skill_dependencies (
 skill_id TEXT NOT NULL REFERENCES skills(id), depends_on_skill_id TEXT NOT NULL REFERENCES skills(id),
 weight REAL NOT NULL DEFAULT 1.0 CHECK(weight>0), reason_ru TEXT NOT NULL,
 PRIMARY KEY(skill_id,depends_on_skill_id), CHECK(skill_id<>depends_on_skill_id)
);
CREATE TABLE IF NOT EXISTS skill_opportunities (
 id INTEGER PRIMARY KEY, skill_id TEXT NOT NULL REFERENCES skills(id),
 source_type TEXT NOT NULL CHECK(source_type IN ('game','puzzle','sparring','cognitive','master_game','repertoire','exam')),
 source_ref TEXT NOT NULL, game_id INTEGER, ply INTEGER, fen TEXT NOT NULL,
 success INTEGER NOT NULL CHECK(success IN (0,1)), difficulty INTEGER, severity REAL NOT NULL DEFAULT 0,
 occurred_at TEXT NOT NULL, UNIQUE(skill_id,source_type,source_ref)
);
CREATE INDEX IF NOT EXISTS skill_opportunities_lookup ON skill_opportunities(skill_id,source_type,occurred_at);
CREATE INDEX IF NOT EXISTS skill_opportunities_game ON skill_opportunities(game_id,source_type);
CREATE TABLE IF NOT EXISTS skill_assessments (
 skill_id TEXT PRIMARY KEY REFERENCES skills(id), composite_score REAL NOT NULL, raw_success_rate REAL,
 confidence TEXT NOT NULL CHECK(confidence IN ('low','medium','high')), total_opportunities INTEGER NOT NULL,
 breakdown_json TEXT NOT NULL, transfer_gap REAL, interpretation_ru TEXT NOT NULL,
 root_cause_json TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS skill_history (
 id INTEGER PRIMARY KEY, skill_id TEXT NOT NULL REFERENCES skills(id), snapshot_date TEXT NOT NULL,
 composite_score REAL NOT NULL, game_score REAL, training_score REAL, opportunities INTEGER NOT NULL,
 UNIQUE(skill_id,snapshot_date)
);
CREATE TABLE IF NOT EXISTS skill_game_state (
 game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE, fingerprint TEXT NOT NULL
);
PRAGMA user_version=16;
