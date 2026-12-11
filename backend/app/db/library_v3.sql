CREATE TABLE IF NOT EXISTS master_style_baselines (
 id INTEGER PRIMARY KEY, master_name TEXT UNIQUE NOT NULL, label_ru TEXT NOT NULL,
 n_games INTEGER NOT NULL, n_choice_points INTEGER NOT NULL, dimensions_json TEXT NOT NULL,
 description TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=3;
