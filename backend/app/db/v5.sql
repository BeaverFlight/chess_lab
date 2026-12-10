CREATE TABLE coach_patches (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL,
 digest TEXT NOT NULL, selected TEXT NOT NULL, snapshot TEXT NOT NULL,
 created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, undone INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE game_annotations (
 id INTEGER PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES games ON DELETE CASCADE,
 ply INTEGER NOT NULL CHECK(ply>=0), author TEXT NOT NULL,
 content TEXT NOT NULL, patch_id INTEGER REFERENCES coach_patches
);
INSERT INTO game_annotations(game_id,ply,author,content)
 SELECT game_id,ply,'blind',json_object('comment',user_comment,'psych_tags',json(psych_tags))
 FROM moves WHERE user_comment<>'' OR psych_tags<>'[]';
CREATE UNIQUE INDEX blind_note ON game_annotations(game_id,ply) WHERE author='blind';
CREATE INDEX annotations_by_game ON game_annotations(game_id,ply);
CREATE TABLE master_lessons (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, collection TEXT NOT NULL,
 pgn TEXT NOT NULL, side TEXT NOT NULL, content TEXT NOT NULL
);
ALTER TABLE puzzles ADD COLUMN mode TEXT NOT NULL DEFAULT 'standard';
PRAGMA user_version=5;
