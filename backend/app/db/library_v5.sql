CREATE TABLE IF NOT EXISTS opening_catalog (
 id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, side TEXT NOT NULL CHECK(side IN ('white','black')),
 family_ru TEXT NOT NULL, eco_prefix TEXT NOT NULL, start_moves_uci TEXT NOT NULL,
 style_profile_json TEXT NOT NULL, target_skills_json TEXT NOT NULL, structures_json TEXT NOT NULL,
 description_ru TEXT NOT NULL
);
PRAGMA user_version=5;
