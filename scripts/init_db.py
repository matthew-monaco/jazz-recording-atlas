#!/usr/bin/env python3
"""Initialize the Atlas SQLite database from the canonical SQL schema.

Creates the target database (default: data/atlas.sqlite3) and applies
 data/schema.sql. This is a setup utility; it does not import recording data.
"""
from pathlib import Path
import argparse
import sqlite3
ROOT = Path(__file__).resolve().parents[1]
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    args = parser.parse_args()
    path = Path(args.db); path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
    print(f"Initialized {path}")
if __name__ == "__main__": main()
