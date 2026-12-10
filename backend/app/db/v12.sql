CREATE TABLE IF NOT EXISTS eval_pv_hints (
 engine_key TEXT NOT NULL,
 position_key TEXT NOT NULL,
 root_key TEXT NOT NULL,
 root_depth INTEGER NOT NULL,
 rank INTEGER NOT NULL,
 offset INTEGER NOT NULL,
 pv TEXT NOT NULL,
 PRIMARY KEY(engine_key,position_key)
);
PRAGMA user_version=12;
