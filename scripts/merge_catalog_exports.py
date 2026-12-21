#!/usr/bin/env python3
"""Preserve previously published recording entries while adding refreshed data.

This is a continuity safeguard for cache misses/eviction. Fresh database values
win when present; older non-empty fields and recordings absent from the current
working database are retained rather than silently disappearing from the site.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any


def merge_value(old: Any, fresh: Any) -> Any:
    if fresh is None or fresh == "" or fresh == []:
        return old if old not in (None, "", []) else fresh
    if isinstance(old, dict) and isinstance(fresh, dict):
        result = dict(old)
        for key, value in fresh.items():
            result[key] = merge_value(old.get(key), value) if key in old else value
        return result
    if isinstance(old, list) and isinstance(fresh, list):
        result = []
        seen = set()
        for item in fresh + old:
            marker = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if marker not in seen:
                seen.add(marker)
                result.append(item)
        return result
    return fresh


def recording_identity_basis(record: dict) -> set[str]:
    return {
        str(item.get("value"))
        for item in record.get("fieldEvidence", [])
        if item.get("field") == "identity_basis" and item.get("value")
    }


def validate_batch_overlaps(preserve: list[dict], current: list[dict]) -> set[str]:
    """Allow enrichment only when recording identity and Spotify mapping are unchanged."""
    old_by_id = {item["id"]: item for item in preserve if item.get("id")}
    old_spotify_to_id = {
        item.get("spotify", {}).get("trackId"): item["id"]
        for item in preserve
        if item.get("id") and item.get("spotify", {}).get("trackId")
    }
    current_ids = [item.get("id") for item in current]
    if None in current_ids or len(set(current_ids)) != len(current_ids):
        raise ValueError("Batch recording IDs are missing or duplicated.")
    current_spotify = [
        item.get("spotify", {}).get("trackId")
        for item in current
    ]
    if None in current_spotify or len(set(current_spotify)) != len(current_spotify):
        raise ValueError("Batch Spotify IDs are missing or duplicated.")

    overlaps: set[str] = set()
    for item in current:
        recording_id = item["id"]
        spotify_id = item.get("spotify", {}).get("trackId")
        previous = old_by_id.get(recording_id)
        if previous is not None:
            old_basis = recording_identity_basis(previous)
            new_basis = recording_identity_basis(item)
            if not old_basis or old_basis != new_basis:
                raise ValueError(
                    f"Recording ID {recording_id} overlaps without identical, evidenced identity basis."
                )
            old_spotify = (previous.get("spotify") or {}).get("trackId")
            if not old_spotify or old_spotify != spotify_id:
                raise ValueError(
                    f"Existing recording {recording_id} has a conflicting Spotify mapping."
                )
            overlaps.add(recording_id)
        elif spotify_id in old_spotify_to_id:
            raise ValueError(
                f"Spotify track {spotify_id} is already assigned to different recording "
                f"{old_spotify_to_id[spotify_id]}."
            )
    return overlaps


def merge_catalogs(preserve: list[dict], current: list[dict], drop_ids: set[str] | None = None) -> list[dict]:
    dropped = drop_ids or set()
    by_id = {item["id"]: item for item in preserve if item.get("id") and item["id"] not in dropped}
    for item in current:
        recording_id = item.get("id")
        if not recording_id or recording_id in dropped:
            continue
        by_id[recording_id] = merge_value(by_id.get(recording_id, {}), item)
    return sorted(by_id.values(), key=lambda item: (str(item.get("title") or "").casefold(), item.get("id", "")))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preserve", required=True)
    parser.add_argument("--current", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--db", help="Optional catalog database; excludes recording IDs already merged into survivors.")
    args = parser.parse_args()
    preserved = json.loads(Path(args.preserve).read_text(encoding="utf-8"))
    current = json.loads(Path(args.current).read_text(encoding="utf-8"))
    dropped = set()
    if args.db:
        with sqlite3.connect(args.db) as db:
            dropped = {row[0] for row in db.execute("SELECT merged_id FROM merge_decision WHERE entity_type='recording' AND decision='merged'")}
    merged = merge_catalogs(preserved, current, dropped)
    Path(args.out).write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Preserved {len(preserved)} prior entries; published {len(merged)} unique recordings.")


if __name__ == "__main__":
    main()
