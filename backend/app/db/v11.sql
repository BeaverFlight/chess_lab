CREATE TABLE IF NOT EXISTS eval_cache_v2 (
 engine_key TEXT NOT NULL,
 position_key TEXT NOT NULL,
 depth INTEGER NOT NULL,
 multipv INTEGER NOT NULL,
 value TEXT NOT NULL,
 PRIMARY KEY(engine_key,position_key,depth,multipv)
);
PRAGMA user_version=11;
