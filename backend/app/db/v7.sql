CREATE TABLE IF NOT EXISTS library_progress(
 item_type TEXT NOT NULL,
 item_id INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'new',
 wins INTEGER NOT NULL DEFAULT 0,
 attempts INTEGER NOT NULL DEFAULT 0,
 best_score REAL,
 fsrs_card TEXT,
 due TEXT,
 updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(item_type,item_id)
);
CREATE INDEX IF NOT EXISTS library_progress_due ON library_progress(item_type,due,status);
CREATE TABLE IF NOT EXISTS woodpecker_runs(
 id INTEGER PRIMARY KEY,
 set_id INTEGER NOT NULL REFERENCES woodpecker_sets ON DELETE CASCADE,
 round INTEGER NOT NULL,
 seconds REAL NOT NULL,
 accuracy REAL NOT NULL,
 correct INTEGER NOT NULL,
 attempts INTEGER NOT NULL,
 finished TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(set_id,round)
);
CREATE TABLE IF NOT EXISTS vision_scores(
 id INTEGER PRIMARY KEY,
 mode TEXT NOT NULL,
 score INTEGER NOT NULL,
 accuracy REAL NOT NULL,
 duration REAL NOT NULL,
 created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS vision_scores_mode ON vision_scores(mode,score,created);
CREATE TABLE IF NOT EXISTS daily_sessions(
 id INTEGER PRIMARY KEY,
 session_date TEXT NOT NULL,
 playlist_json TEXT NOT NULL,
 completed INTEGER NOT NULL DEFAULT 0,
 total INTEGER NOT NULL,
 streak INTEGER NOT NULL DEFAULT 1,
 updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(session_date)
);
ALTER TABLE woodpecker_sets ADD COLUMN theme_filters TEXT NOT NULL DEFAULT '[]';
ALTER TABLE woodpecker_sets ADD COLUMN personal_percent INTEGER NOT NULL DEFAULT 0;
ALTER TABLE woodpecker_sets ADD COLUMN correct INTEGER NOT NULL DEFAULT 0;
ALTER TABLE woodpecker_sets ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
PRAGMA user_version=7;
