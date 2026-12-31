#!/usr/bin/env python3
"""Check whether an existing local Discogs stage is reusable without rereading XML."""
from __future__ import annotations
import argparse, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE_DIR=Path("/mnt/e/MusicBrainzShadow/discogs-dumps/2026-12-01")
OUTPUT_DIR=ROOT/"artifacts"/"discogs-2026-12-01"
SOURCES={
 "masters":(SOURCE_DIR/"discogs_20261201_masters.xml.gz",OUTPUT_DIR/"jazz-masters.jsonl",OUTPUT_DIR/"masters-stage-summary.json"),
 "releases":(SOURCE_DIR/"discogs_20261201_releases.xml.gz",OUTPUT_DIR/"jazz-releases.jsonl",OUTPUT_DIR/"stage-summary.json"),
}

def reusable(kind):
    source,output,summary=SOURCES[kind]
    try:
        record=json.loads(summary.read_text(encoding="utf-8"))
        stat=source.stat()
        return (record.get("status")=="completed" and
                Path(record.get("source","")).resolve()==source.resolve() and
                record.get("source_bytes")==stat.st_size and
                record.get("source_mtime_ns")==stat.st_mtime_ns and
                Path(record.get("output","")).resolve()==output.resolve() and
                output.is_file() and output.stat().st_size>0)
    except (OSError,ValueError,TypeError,json.JSONDecodeError):
        return False

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kind",choices=tuple(SOURCES),required=True)
    kind=p.parse_args().kind
    ok=reusable(kind)
    print(f"{kind} stage {'reusable' if ok else 'missing or stale'}")
    raise SystemExit(0 if ok else 1)

if __name__=="__main__": main()
