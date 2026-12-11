CREATE TABLE IF NOT EXISTS opening_graph_nodes (
 id INTEGER PRIMARY KEY AUTOINCREMENT, side TEXT NOT NULL CHECK(side IN ('white','black')),
 pos_key TEXT NOT NULL, fen_sample TEXT NOT NULL, opening_family TEXT NOT NULL DEFAULT '',
 label TEXT NOT NULL DEFAULT '', plan_passport_json TEXT NOT NULL DEFAULT '{}',
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), UNIQUE(side,pos_key)
);
CREATE TABLE IF NOT EXISTS opening_graph_edges (
 id INTEGER PRIMARY KEY AUTOINCREMENT, side TEXT NOT NULL CHECK(side IN ('white','black')),
 from_node_id INTEGER NOT NULL REFERENCES opening_graph_nodes(id) ON DELETE CASCADE,
 to_node_id INTEGER NOT NULL REFERENCES opening_graph_nodes(id) ON DELETE CASCADE,
 move_uci TEXT NOT NULL, move_san TEXT NOT NULL,
 quality TEXT NOT NULL DEFAULT 'main' CHECK(quality IN ('main','sideline','trap','bad')),
 comment TEXT NOT NULL DEFAULT '', stop_rule TEXT NOT NULL DEFAULT '', arrows_json TEXT NOT NULL DEFAULT '[]',
 fsrs_card TEXT, due TEXT, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 custom INTEGER NOT NULL DEFAULT 0 CHECK(custom IN (0,1)), UNIQUE(side,from_node_id,move_uci)
);
CREATE INDEX IF NOT EXISTS opening_graph_incoming ON opening_graph_edges(to_node_id,active);
CREATE TABLE IF NOT EXISTS opening_graph_sources (
 edge_id INTEGER NOT NULL REFERENCES opening_graph_edges(id) ON DELETE CASCADE,
 study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
 PRIMARY KEY(edge_id,study_id)
);
CREATE TABLE IF NOT EXISTS opening_plan_sessions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, node_id INTEGER NOT NULL REFERENCES opening_graph_nodes(id) ON DELETE CASCADE,
 sparring_id INTEGER NOT NULL REFERENCES sparring_positions(id), payload_json TEXT NOT NULL,
 completed INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=18;
