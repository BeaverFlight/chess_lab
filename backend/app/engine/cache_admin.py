"""Offline legacy cache maintenance. Run with ChessLab stopped."""
import argparse
import sqlite3
from datetime import datetime

from app.config import data_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--purge-legacy", action="store_true", help="Delete old eval_cache rows after backup")
    parser.add_argument("--yes", action="store_true", help="Explicitly confirm deletion")
    args = parser.parse_args()
    path = data_dir() / "chesslab.sqlite3"
    if not path.is_file():
        parser.error("Personal database does not exist")
    with sqlite3.connect(path) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 12:
            parser.error("Start updated ChessLab once before using this tool")
        for table in ("eval_cache", "eval_cache_v2", "eval_pv_hints"):
            print(table, conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
        if not args.purge_legacy:
            return
        if not args.yes:
            parser.error("Explicit confirmation required: --yes")
        if conn.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
            parser.error("Stop ChessLab and finish or interrupt the running batch")
        backup = path.with_name("chesslab-before-legacy-purge-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".sqlite3")
        with sqlite3.connect(backup) as target:
            conn.backup(target)
        with conn:
            conn.execute("DELETE FROM eval_cache")
        print("Old cache cleared; backup:", backup)
        print("New cache, reviews and personal data are unchanged. SQLite can reuse freed pages.")


if __name__ == "__main__":
    main()
