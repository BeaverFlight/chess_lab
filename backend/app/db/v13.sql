ALTER TABLE eval_cache_v2 RENAME TO eval_cache_v12_migration;
CREATE TABLE eval_cache_v2 (
 id INTEGER PRIMARY KEY,
 fen_key TEXT NOT NULL DEFAULT '',
 reversible_hash TEXT NOT NULL DEFAULT '',
 engine_id TEXT NOT NULL DEFAULT '',
 depth INTEGER NOT NULL,
 multipv INTEGER NOT NULL,
 cp INTEGER,
 mate INTEGER,
 pv_json TEXT NOT NULL DEFAULT '[]',
 iterations_json TEXT NOT NULL DEFAULT '[]',
 stability_json TEXT NOT NULL DEFAULT '{}',
 origin TEXT NOT NULL DEFAULT 'batch',
 keep_for_convergence INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 engine_key TEXT NOT NULL,
 position_key TEXT NOT NULL,
 value TEXT NOT NULL,
 UNIQUE(fen_key,reversible_hash,engine_id,depth,multipv),
 UNIQUE(engine_key,position_key,depth,multipv)
);
INSERT INTO eval_cache_v2(fen_key,reversible_hash,engine_id,depth,multipv,cp,mate,pv_json,engine_key,position_key,value)
 SELECT '',position_key,engine_key,depth,multipv,json_extract(value,'$.cp'),json_extract(value,'$.mate'),
 coalesce(json_extract(value,'$.top_lines'),'[]'),engine_key,position_key,value FROM eval_cache_v12_migration;
DROP TABLE eval_cache_v12_migration;
CREATE INDEX eval_cache_fen_lookup ON eval_cache_v2(fen_key,reversible_hash,engine_id,depth,multipv);
ALTER TABLE reviews ADD COLUMN iterations_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE reviews ADD COLUMN stability_json TEXT NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS refinement_queue(
 id INTEGER PRIMARY KEY,game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
 ply INTEGER NOT NULL,fen TEXT NOT NULL,target_depth INTEGER NOT NULL,target_multipv INTEGER NOT NULL,
 reason TEXT NOT NULL,priority INTEGER NOT NULL DEFAULT 3,status TEXT NOT NULL DEFAULT 'pending'
 CHECK(status IN ('pending','running','done','failed')),created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 error TEXT,result_json TEXT
);
CREATE INDEX IF NOT EXISTS refinement_pending ON refinement_queue(status,priority,id);
CREATE TABLE IF NOT EXISTS engine_benchmarks(
 id INTEGER PRIMARY KEY,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,name TEXT NOT NULL,
 engine_id TEXT NOT NULL,config_json TEXT NOT NULL,cache_mode TEXT NOT NULL CHECK(cache_mode IN ('cold','warm')),
 sample_size INTEGER NOT NULL,total_time_ms INTEGER NOT NULL,avg_nps REAL NOT NULL,
 positions_per_min REAL NOT NULL,details_json TEXT NOT NULL
);
PRAGMA user_version=13;
