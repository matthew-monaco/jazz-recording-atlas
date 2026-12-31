#!/usr/bin/env python3
"""Stream Discogs Master dump records and retain Jazz family-level evidence."""
from __future__ import annotations

import argparse
import gzip
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import BinaryIO, Iterator

from scripts.parse_discogs import (
    child_text,
    is_jazz_release,
    parse_artist_credits,
    text_list,
)


def parse_master(element: ET.Element) -> dict:
    master_id = element.get("id")
    return {
        "discogs_master_id": master_id,
        "main_release_discogs_id": child_text(element, "main_release"),
        "title": child_text(element, "title") or "",
        "year": child_text(element, "year"),
        "artists": parse_artist_credits(element, "artists"),
        "genres": text_list(element, "genres/genre"),
        "styles": text_list(element, "styles/style"),
        "source_id": "discogs-data-dump",
        "source_url": f"https://www.discogs.com/master/{master_id}" if master_id else None,
    }


def iter_jazz_masters(stream: BinaryIO, limit: int | None = None) -> Iterator[dict]:
    emitted = 0
    context = ET.iterparse(stream, events=("start", "end"))
    _event, root = next(context)
    for event, element in context:
        if event != "end" or element.tag != "master":
            continue
        record = parse_master(element)
        root.remove(element)
        if not is_jazz_release(record):
            continue
        yield record
        emitted += 1
        if limit is not None and emitted >= limit:
            return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Local Discogs masters XML or XML.GZ dump")
    parser.add_argument("--output", required=True, help="Output JSONL path")
    parser.add_argument("--limit", type=int, default=None, help="Optional Jazz master limit for smoke tests")
    args = parser.parse_args()
    opener = gzip.open if args.input.lower().endswith(".gz") else open
    count = 0
    with opener(args.input, "rb") as source, Path(args.output).open("w", encoding="utf-8") as output:
        for record in iter_jazz_masters(source, args.limit):
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    print(f"Exported {count} Jazz Discogs masters to {args.output}")


if __name__ == "__main__":
    main()
