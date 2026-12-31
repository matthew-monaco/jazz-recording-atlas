#!/usr/bin/env python3
"""Stage the explicitly allow-listed Discogs Masters dump without scanning E:."""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.parse_discogs_masters import iter_jazz_masters

SOURCE_DIR = Path("/mnt/e/MusicBrainzShadow/discogs-dumps/2026-12-01")
SOURCE_FILE = SOURCE_DIR / "discogs_20261201_masters.xml.gz"
DERIVED_ROOT = ROOT / "artifacts"
OUTPUT_DIR = DERIVED_ROOT / "discogs-2026-12-01"
OUTPUT_FILE = OUTPUT_DIR / "jazz-masters.jsonl"
SUMMARY_FILE = OUTPUT_DIR / "masters-stage-summary.json"


def validate_paths(source: Path, output: Path) -> None:
    source = source.resolve(strict=True)
    if source != SOURCE_FILE.resolve(strict=False):
        raise ValueError(f"Refusing to read outside the approved Discogs Masters file: {source}")
    if not source.is_file() or source.name.endswith(".partial"):
        raise ValueError("Approved Discogs Masters dump must be a complete regular file")
    output = output.resolve(strict=False)
    source_dir = SOURCE_DIR.resolve(strict=False)
    if output == source_dir or source_dir in output.parents or output in source_dir.parents:
        raise ValueError("Derived output must be separate from the source dump directory")
    derived_root = DERIVED_ROOT.resolve(strict=False)
    if output != derived_root and derived_root not in output.parents:
        raise ValueError(f"Derived output must stay inside the runner workspace: {output}")
    if output == source:
        raise ValueError("Derived output must not overwrite the source dump")


def stage(source: Path = SOURCE_FILE, output: Path = OUTPUT_FILE) -> dict:
    validate_paths(source, output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".partial")
    count = 0
    try:
        with gzip.open(source, "rb") as stream, temporary.open("w", encoding="utf-8", newline="\n") as target:
            for record in iter_jazz_masters(stream):
                target.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                count += 1
        temporary.replace(output)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    summary = {
        "status": "completed",
        "source": str(source),
        "source_bytes": source.stat().st_size,
        "source_mtime_ns": source.stat().st_mtime_ns,
        "source_modified": False,
        "source_scope": "one explicitly allow-listed Discogs Masters XML.GZ file",
        "folders_enumerated": 0,
        "other_dump_files_opened": 0,
        "jazz_masters_written": count,
        "output": str(output),
        "publication": "not_published",
    }
    (output.parent / SUMMARY_FILE.name).write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    try:
        stage()
    except (OSError, ValueError, EOFError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
