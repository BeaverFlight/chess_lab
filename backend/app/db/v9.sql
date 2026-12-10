ALTER TABLE master_lessons RENAME TO pre_v9_master_lessons;
CREATE TABLE master_lessons (
 id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, collection TEXT NOT NULL,
 pgn TEXT NOT NULL, side TEXT NOT NULL, content TEXT NOT NULL
);
INSERT INTO master_lessons(id,title,collection,pgn,side,content)
 SELECT id,title,collection,pgn,side,content FROM pre_v9_master_lessons;
DROP TABLE pre_v9_master_lessons;
CREATE TABLE master_runs (
 id TEXT PRIMARY KEY, lesson_id INTEGER NOT NULL, cursor INTEGER NOT NULL DEFAULT 0,
 failures INTEGER NOT NULL DEFAULT 0, score INTEGER NOT NULL DEFAULT 0, finished INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE repertoire_cards (
 id INTEGER PRIMARY KEY, side TEXT NOT NULL, position_key TEXT NOT NULL,
 fen TEXT NOT NULL, moves TEXT NOT NULL, UNIQUE(side,position_key)
);
ALTER TABLE sparring_runs ADD COLUMN saved_game_id INTEGER REFERENCES games ON DELETE SET NULL;
CREATE TABLE prophylaxis_steps (drill_id INTEGER PRIMARY KEY);
PRAGMA user_version=9;
