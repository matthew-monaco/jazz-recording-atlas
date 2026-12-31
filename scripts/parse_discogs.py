#!/usr/bin/env python3
"""Stream Discogs release-dump records and retain Jazz release credits.

This parser intentionally excludes images, videos, marketplace fields, and user data.
It is a staging utility: parsed credits are not attached to recordings until a separate
matching step establishes a sufficiently strong recording identity.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import BinaryIO, Iterator


def child_text(parent: ET.Element, path: str) -> str | None:
    element = parent.find(path)
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value or None


def text_list(parent: ET.Element, path: str) -> list[str]:
    return [
        value for element in parent.findall(path)
        if (value := (element.text or "").strip())
    ]


def parse_duration(value: str | None) -> int | None:
    if not value:
        return None
    parts = value.strip().split(":")
    try:
        numbers = [int(part) for part in parts]
    except ValueError:
        return None
    if len(numbers) == 2 and numbers[0] >= 0 and 0 <= numbers[1] < 60:
        return (numbers[0] * 60 + numbers[1]) * 1000
    if len(numbers) == 3 and numbers[0] >= 0 and 0 <= numbers[1] < 60 and 0 <= numbers[2] < 60:
        return (numbers[0] * 3600 + numbers[1] * 60 + numbers[2]) * 1000
    return None


def parse_artist_credits(parent: ET.Element, section: str) -> list[dict[str, str | None]]:
    credits = []
    for artist in parent.findall(f"{section}/artist"):
        artist_id = child_text(artist, "id")
        name = child_text(artist, "name")
        if not artist_id and not name:
            continue
        credits.append({
            "discogs_artist_id": artist_id,
            "name": name,
            "anv": child_text(artist, "anv"),
            "join": child_text(artist, "join"),
            "role": child_text(artist, "role"),
            "tracks": child_text(artist, "tracks"),
        })
    return credits


def iter_track_elements(tracklist: ET.Element) -> Iterator[ET.Element]:
    for child in tracklist:
        if child.tag != "track":
            continue
        yield child
        sub_tracks = child.find("sub_tracks")
        if sub_tracks is not None:
            yield from iter_track_elements(sub_tracks)


def parse_track(track: ET.Element, order: int) -> dict:
    return {
        "order": order,
        "position": track.get("position") or child_text(track, "position"),
        "title": child_text(track, "title") or "",
        "duration_ms": parse_duration(child_text(track, "duration")),
        "artists": parse_artist_credits(track, "artists"),
        "credits": parse_artist_credits(track, "extraartists"),
    }


def parse_release(element: ET.Element) -> dict:
    release_id = element.get("id")
    tracklist = element.find("tracklist")
    tracks = (
        [parse_track(track, i) for i, track in enumerate(iter_track_elements(tracklist), 1)]
        if tracklist is not None else []
    )
    labels = [
        {
            "discogs_label_id": label.get("id"),
            "name": label.get("name"),
            "catalog_number": label.get("catno"),
        }
        for label in element.findall("labels/label")
    ]
    formats = []
    for item in element.findall("formats/format"):
        formats.append({
            "name": item.get("name"),
            "quantity": item.get("qty"),
            "descriptions": text_list(item, "descriptions/description"),
        })
    identifiers = [
        {"type": item.get("type"), "value": item.get("value"), "description": item.get("description")}
        for item in element.findall("identifiers/identifier")
        if item.get("type") and item.get("value")
    ]
    return {
        "discogs_release_id": release_id,
        "discogs_master_id": element.get("master_id"),
        "title": child_text(element, "title") or "",
        "released": child_text(element, "released"),
        "year": child_text(element, "year"),
        "country": child_text(element, "country"),
        "formats": formats,
        "genres": text_list(element, "genres/genre"),
        "styles": text_list(element, "styles/style"),
        "artists": parse_artist_credits(element, "artists"),
        "credits": parse_artist_credits(element, "extraartists"),
        "labels": labels,
        "identifiers": identifiers,
        "tracks": tracks,
        "source_id": "discogs-data-dump",
        "source_url": f"https://www.discogs.com/release/{release_id}" if release_id else None,
    }


RELATED_JAZZ_STYLES = {
    "swing", "big band", "dixieland", "trad jazz", "bebop", "hard bop",
    "post bop", "cool jazz", "modal jazz", "free jazz", "avant garde jazz",
    "spiritual jazz", "vocal jazz", "latin jazz", "afro cuban jazz",
    "gypsy jazz", "jazz manouche", "jazz funk", "jazz fusion", "acid jazz",
    "nu jazz", "smooth jazz", "contemporary jazz", "chamber jazz",
    "third stream", "ethio jazz", "stride", "ragtime", "bossa nova",
}


def normalize_style(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def is_jazz_release(record: dict) -> bool:
    if any(genre.casefold() == "jazz" for genre in record["genres"]):
        return True
    return any(
        "jazz" in style.casefold() or normalize_style(style) in RELATED_JAZZ_STYLES
        for style in record["styles"]
    )


def iter_jazz_releases(\n    stream: BinaryIO, limit: int | None = None, include_master_ids: set[str] | None = None\n) -> Iterator[dict]:
    emitted = 0
    context = ET.iterparse(stream, events=("start", "end"))
    _event, root = next(context)
    for event, element in context:
        if event != "end" or element.tag != "release":
            continue
        record = parse_release(element)
        root.remove(element)
        master_id = str(record.get("discogs_master_id") or "").strip()
        if not is_jazz_release(record) and not (include_master_ids and master_id in include_master_ids):
            continue
        yield record
        emitted += 1
        if limit is not None and emitted >= limit:
            return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Local Discogs releases XML or XML.GZ dump")
    parser.add_argument("--output", required=True, help="Output JSONL path")
    parser.add_argument("--limit", type=int, default=None, help="Optional Jazz release limit for smoke tests")
    args = parser.parse_args()
    opener = gzip.open if args.input.lower().endswith(".gz") else open
    count = 0
    with opener(args.input, "rb") as source, Path(args.output).open("w", encoding="utf-8") as output:
        for record in iter_jazz_releases(source, args.limit):
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    print(f"Exported {count} Jazz releases to {args.output}")


if __name__ == "__main__":
    main()
