CREATE TABLE IF NOT EXISTS games (
 end_key TEXT,
 white_elo INTEGER,
 black_elo INTEGER,
 termination TEXT NOT NULL DEFAULT '',
 is_rated INTEGER NOT NULL DEFAULT 1,
 ply_count INTEGER NOT NULL DEFAULT 0,
 peak_win_pct REAL,
 min_win_pct REAL,
 blown_win INTEGER NOT NULL DEFAULT 0,
 id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE, url TEXT, white TEXT NOT NULL,
 black TEXT NOT NULL, result TEXT NOT NULL, played TEXT NOT NULL, opening TEXT NOT NULL,
 eco TEXT NOT NULL, control TEXT NOT NULL, category TEXT NOT NULL, start_fen TEXT NOT NULL,
 pgn TEXT NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0,
 pawn_structure TEXT NOT NULL DEFAULT '', user_castled_ply INTEGER,
 castling_type TEXT NOT NULL DEFAULT 'none', opposite_castling INTEGER NOT NULL DEFAULT 0,
 game_volatility REAL, game_character TEXT NOT NULL DEFAULT '', sharpness REAL,
 elo_diff INTEGER, loss_autopsy_category TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS game_url ON games(url) WHERE url IS NOT NULL;
CREATE TABLE IF NOT EXISTS moves (
 user_comment TEXT NOT NULL DEFAULT '',
 psych_tags TEXT NOT NULL DEFAULT '[]',
 game_id INTEGER NOT NULL REFERENCES games ON DELETE CASCADE, ply INTEGER NOT NULL,
 side TEXT NOT NULL, san TEXT NOT NULL, uci TEXT NOT NULL, fen TEXT NOT NULL,
 piece TEXT NOT NULL, phase TEXT NOT NULL, clock REAL, spent REAL,
 PRIMARY KEY(game_id,ply)
);
CREATE TABLE IF NOT EXISTS reviews (
 cp_before INTEGER,
 mate_before INTEGER,
 cpl_loss INTEGER NOT NULL DEFAULT 0,
 strict_accuracy REAL NOT NULL DEFAULT 100,
 is_top1 INTEGER NOT NULL DEFAULT 0,
 is_competitive INTEGER NOT NULL DEFAULT 1,
 top_lines TEXT NOT NULL DEFAULT '[]',
 missed_motifs TEXT NOT NULL DEFAULT '[]',
 allowed_motifs TEXT NOT NULL DEFAULT '[]',
 is_bad_exchange INTEGER NOT NULL DEFAULT 0,
 refutation_pv TEXT NOT NULL DEFAULT '[]',
 game_id INTEGER NOT NULL, ply INTEGER NOT NULL, cp INTEGER, mate INTEGER, best TEXT,
 pv TEXT NOT NULL, loss REAL NOT NULL, accuracy REAL NOT NULL, label TEXT NOT NULL,
 motifs TEXT NOT NULL, critical_gap_cp INTEGER, PRIMARY KEY(game_id,ply),
 FOREIGN KEY(game_id,ply) REFERENCES moves ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS eval_cache (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
 telemetry TEXT,
 selected_ids TEXT NOT NULL DEFAULT '[]',
 completed_ids TEXT NOT NULL DEFAULT '[]',
 id INTEGER PRIMARY KEY, status TEXT NOT NULL, total INTEGER NOT NULL, done INTEGER NOT NULL DEFAULT 0,
 errors TEXT NOT NULL DEFAULT '[]', created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS studies (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, side TEXT NOT NULL,
 book TEXT NOT NULL DEFAULT '', pgn TEXT NOT NULL, updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS puzzles (
 unlock_at TEXT,
 played_uci TEXT,
 refutation_pv TEXT,
 prompt TEXT,
 explanation TEXT,
 id INTEGER PRIMARY KEY, external_id TEXT NOT NULL UNIQUE, fen TEXT NOT NULL,
 line TEXT NOT NULL, themes TEXT NOT NULL, rating INTEGER, source TEXT NOT NULL,
 due TEXT NOT NULL, card TEXT, game_id INTEGER REFERENCES games ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS puzzle_due ON puzzles(due,source);
CREATE TABLE IF NOT EXISTS prescriptions (
 id INTEGER PRIMARY KEY, content TEXT NOT NULL UNIQUE, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE sparring_positions (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, fen TEXT NOT NULL,
 side TEXT NOT NULL, bot_elo INTEGER NOT NULL, goal TEXT NOT NULL,
 move_limit INTEGER NOT NULL DEFAULT 30, hint TEXT NOT NULL DEFAULT '',
 wins INTEGER NOT NULL DEFAULT 0, target_wins INTEGER NOT NULL DEFAULT 3,
 game_id INTEGER REFERENCES games ON DELETE SET NULL
);
CREATE TABLE sparring_runs (
 id TEXT PRIMARY KEY, position_id INTEGER NOT NULL REFERENCES sparring_positions,
 moves TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'playing'
);
CREATE TABLE woodpecker_sets (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, puzzle_ids TEXT NOT NULL,
 round INTEGER NOT NULL DEFAULT 1, cursor INTEGER NOT NULL DEFAULT 0,
 started TEXT NOT NULL, round_seconds REAL NOT NULL DEFAULT 0, last_seconds REAL
);

CREATE TABLE woodpecker_rounds (
 set_id INTEGER NOT NULL REFERENCES woodpecker_sets ON DELETE CASCADE,
 round INTEGER NOT NULL, seconds REAL NOT NULL, finished TEXT NOT NULL,
 PRIMARY KEY(set_id,round)
);
CREATE INDEX IF NOT EXISTS moves_position_fen ON moves(fen);
PRAGMA user_version=4;
