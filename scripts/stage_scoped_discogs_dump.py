#!/usr/bin/env python3
"""Stage the one approved Discogs release dump without exploring the rest of E:.

Only the allow-listed releases XML.GZ file is opened. Jazz master IDs come from
the already-staged derived JSONL; the artists and labels dumps remain untouched.
Derived JSONL and its summary are written inside the checked-out runner workspace, never on E:.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.parse_discogs import iter_jazz_releases

SOURCE_DIR = Path("/mnt/e/MusicBrainzShadow/discogs-dumps/2026-12-01")
SOURCE_FILE = SOURCE_DIR / "discogs_20261201_releases.xml.gz"
DERIVED_ROOT = ROOT / "artifacts"
OUTPUT_DIR = DERIVED_ROOT / "discogs-2026-12-01"
OUTPUT_FILE = OUTPUT_DIR / "jazz-releases.jsonl"
MASTER_JSONL = OUTPUT_DIR / "jazz-masters.jsonl"
SUMMARY_FILE = OUTPUT_DIR / "stage-summary.json"


def validate_paths(source: Path, output: Path) -> None:
    """Fail closed unless the source is the one explicitly approved dump file."""
    source = source.resolve(strict=True)
    expected_source = SOURCE_FILE.resolve(strict=False)
    if source != expected_source:
        raise ValueError(f"Refusing to read outside the approved Discogs file: {source}")
    if not source.is_file() or source.name.endswith(".partial"):
        raise ValueError("Approved Discogs release dump must be a complete regular file")
    output = output.resolve(strict=False)
    source_dir = SOURCE_DIR.resolve(strict=False)
    if output == source_dir or source_dir in output.parents or output in source_dir.parents:
        raise ValueError("Derived output must be separate from the source dump directory")
    derived_root = DERIVED_ROOT.resolve(strict=False)
    if output != derived_root and derived_root not in output.parents:
        raise ValueError(f"Derived output must stay inside the runner workspace: {output}")
    if output == source or output == source.with_suffix(""):
        raise ValueError("Derived output must not overwrite the source dump")


def stage(source: Path = SOURCE_FILE, output: Path = OUTPUT_FILE) -> dict:
    validate_paths(source, output)
    master_jsonl = MASTER_JSONL.resolve(strict=True)
    source_dir = SOURCE_DIR.resolve(strict=False)
    derived_root = DERIVED_ROOT.resolve(strict=False)
    if master_jsonl != derived_root and derived_root not in master_jsonl.parents:
        raise ValueError("Jazz Masters staging input must be inside the runner workspace artifacts")
    if source_dir in master_jsonl.parents:
        raise ValueError("Jazz Masters staging input must be outside the source dump directory")
    master_ids = set()
    with master_jsonl.open(encoding="utf-8") as master_stream:
        for line_number, line in enumerate(master_stream, start=1):
            if not line.strip():
                continue
            try:
                master = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"invalid staged Jazz Masters JSONL at line {line_number}: {error}") from error
            master_id = str(master.get("discogs_master_id") or "").strip()
            if not master_id:
                raise ValueError(f"staged Jazz Masters JSONL line {line_number} lacks a master ID")
            master_ids.add(master_id)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".partial")
    count = 0
    try:
        with gzip.open(source, "rb") as stream, temporary.open("w", encoding="utf-8", newline="\n") as target:
            for record in iter_jazz_releases(stream, include_master_ids=master_ids):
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
        "source_scope": "one explicitly allow-listed Discogs releases XML.GZ file",
        "folders_enumerated": 0,
        "other_dump_files_opened": 0,
        "jazz_releases_written": count,
        "jazz_master_ids_used": len(master_ids),
        "release_inclusion_rule": "Jazz genres/styles or membership in a staged Jazz Discogs Master",
        "output": str(output),
        "publication": "not_published",
    }
    summary_path = output.parent / SUMMARY_FILE.name
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    try:
        stage()
    except (OSError, ValueError, EOFError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
