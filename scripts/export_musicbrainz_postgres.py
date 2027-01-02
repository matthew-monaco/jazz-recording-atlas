#!/usr/bin/env python3
"""Run the repository's psql-style MusicBrainz COPY exports using psycopg.

This avoids requiring the PostgreSQL command-line client on the self-hosted runner.
Connection settings are read from the standard PG* environment variables.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

from musicbrainz_postgres_connection import connect_musicbrainz


def copy_statements(source: str):
    """Yield (query, output_path) from psql \\copy statements, respecting SQL quotes."""
    pos = 0
    while True:
        start = source.find("\\copy", pos)
        if start < 0:
            return
        if start and source[start - 1] not in "\r\n":
            pos = start + 5
            continue

        opening = source.find("(", start + 5)
        if opening < 0:
            raise ValueError("Malformed \\copy statement: missing query opening parenthesis")

        depth = 1
        i = opening + 1
        quote = None
        while i < len(source) and depth:
            ch = source[i]
            if quote == "'":
                if ch == "'" and i + 1 < len(source) and source[i + 1] == "'":
                    i += 2
                    continue
                if ch == "'":
                    quote = None
            elif quote == '"':
                if ch == '"' and i + 1 < len(source) and source[i + 1] == '"':
                    i += 2
                    continue
                if ch == '"':
                    quote = None
            elif ch in ("'", '"'):
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1

        if depth:
            raise ValueError("Malformed \\copy statement: unclosed query parenthesis")

        query = source[opening + 1 : i - 1].strip()
        tail = source[i:]
        match = re.match(r"\s+TO\s+'([^']+)'\s+WITH\s*\([^)]*\)\s*;", tail, re.IGNORECASE | re.DOTALL)
        if not match:
            raise ValueError("Malformed \\copy output clause after query")
        yield query, Path(match.group(1))
        pos = i + match.end()


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: export_musicbrainz_postgres.py PATH_TO_SQL", file=sys.stderr)
        return 2

    sql_path = Path(sys.argv[1])
    statements = list(copy_statements(sql_path.read_text(encoding="utf-8")))
    if not statements:
        raise RuntimeError(f"No \\copy statements found in {sql_path}")

    with connect_musicbrainz() as conn:
        for number, (query, output_path) in enumerate(statements, start=1):
            output_path.parent.mkdir(parents=True, exist_ok=True)
            print(f"Export {number}/{len(statements)}: {output_path}", flush=True)
            with conn.cursor(name=f"musicbrainz_export_{number}") as cur:
                cur.execute(query)
                headers = [column.name for column in cur.description]
                rows_written = 0
                with output_path.open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.writer(handle, lineterminator="\n")
                    writer.writerow(headers)
                    while True:
                        rows = cur.fetchmany(10000)
                        if not rows:
                            break
                        writer.writerows([[json.dumps(value, ensure_ascii=False, separators=(",", ":")) if isinstance(value, (dict, list)) else value for value in row] for row in rows])
                        rows_written += len(rows)
            print(f"Wrote {rows_written:,} rows to {output_path}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
