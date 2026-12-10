CREATE TABLE calculation_journal(
 game_id INTEGER NOT NULL, ply INTEGER NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 answer TEXT NOT NULL, feedback TEXT NOT NULL, PRIMARY KEY(game_id,ply),
 FOREIGN KEY(game_id,ply) REFERENCES moves(game_id,ply) ON DELETE CASCADE
);
PRAGMA user_version=10;
