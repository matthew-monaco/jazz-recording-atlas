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


def recording_release_slots(record: dict) -> set[tuple[str, int, int, str]]:
    slots = set()
    for appearance in record.get("releaseAppearances", []):
        release_id = str(appearance.get("releaseId") or "")
        disc = appearance.get("discNumber")
        track = appearance.get("trackNumber")
        title = str(appearance.get("trackTitle") or "").strip().casefold()
        if release_id and isinstance(disc, int) and isinstance(track, int) and title:
            slots.add((release_id, disc, track, title))
    return slots


def recording_external_ids(record: dict, namespace: str) -> set[str]:
    return {
        str(item.get("value"))
        for item in record.get("externalIdentifiers", [])
        if item.get("namespace") == namespace and item.get("value")
    }


def _same_recording_identity(old: dict, fresh: dict) -> bool:
    old_basis = recording_identity_basis(old)
    fresh_basis = recording_identity_basis(fresh)
    if old_basis and fresh_basis and old_basis == fresh_basis:
        return True
    old_mbids = recording_external_ids(old, "musicbrainz-recording")
    fresh_mbids = recording_external_ids(fresh, "musicbrainz-recording")
    if old_mbids and fresh_mbids:
        return bool(old_mbids & fresh_mbids)
    old_slots = recording_release_slots(old)
    fresh_slots = recording_release_slots(fresh)
    return bool(old_slots and old_slots == fresh_slots)


def merge_batch_catalog(preserve: list[dict], current: list[dict]) -> tuple[list[dict], int, int, int]:
    """Merge a verified batch, reconciling exact release-slot/Spotify identity overlaps."""
    old_by_id = {item["id"]: item for item in preserve if item.get("id")}
    old_spotify_to_id: dict[str, str] = {}
    for item in preserve:
        sid = (item.get("spotify") or {}).get("trackId")
        if sid:
            if sid in old_spotify_to_id:
                raise ValueError(f"Existing Spotify track {sid} is assigned to multiple recordings.")
            old_spotify_to_id[sid] = item["id"]

    current_ids = [item.get("id") for item in current]
    if None in current_ids or len(set(current_ids)) != len(current_ids):
        raise ValueError("Batch recording IDs are missing or duplicated.")
    current_spotify = [(item.get("spotify") or {}).get("trackId") for item in current]
    if None in current_spotify or len(set(current_spotify)) != len(current_spotify):
        raise ValueError("Batch Spotify IDs are missing or duplicated.")

    normalized_current: list[dict] = []
    overlap_ids: set[str] = set()
    remapped = 0
    for original in current:
        item = json.loads(json.dumps(original))
        recording_id = item["id"]
        spotify_id = (item.get("spotify") or {}).get("trackId")
        previous = old_by_id.get(recording_id)
        if previous is not None:
            if not _same_recording_identity(previous, item):
                raise ValueError(
                    f"Recording ID {recording_id} overlaps without matching identity evidence."
                )
            old_spotify = (previous.get("spotify") or {}).get("trackId")
            if not old_spotify or old_spotify != spotify_id:
                raise ValueError(
                    f"Existing recording {recording_id} has a conflicting Spotify mapping."
                )
            overlap_ids.add(recording_id)
        elif spotify_id in old_spotify_to_id:
            survivor_id = old_spotify_to_id[spotify_id]
            survivor = old_by_id[survivor_id]
            old_mbids = recording_external_ids(survivor, "musicbrainz-recording")
            fresh_mbids = recording_external_ids(item, "musicbrainz-recording")
            if old_mbids and fresh_mbids and not (old_mbids & fresh_mbids):
                raise ValueError(
                    f"Spotify track {spotify_id} maps to conflicting MusicBrainz recording IDs."
                )
            old_slots = recording_release_slots(survivor)
            fresh_slots = recording_release_slots(item)
            if not old_slots or old_slots != fresh_slots:
                raise ValueError(
                    f"Spotify track {spotify_id} is already assigned to a different recording."
                )
            for evidence in item.get("fieldEvidence", []):
                if evidence.get("field") in {"identity_basis", "tracklist_entry"}:
                    try:
                        value = json.loads(evidence.get("value") or "")
                    except (TypeError, json.JSONDecodeError):
                        continue
                    if value.get("recordingId") == recording_id:
                        value["recordingId"] = survivor_id
                        evidence["value"] = json.dumps(value, ensure_ascii=False)
            item["id"] = survivor_id
            overlap_ids.add(survivor_id)
            remapped += 1
        normalized_current.append(item)

    merged = merge_catalogs(preserve, normalized_current)
    if len({item["id"] for item in merged}) != len(merged):
        raise ValueError("Merged catalogue recording IDs are not unique.")
    merged_spotify = [(item.get("spotify") or {}).get("trackId") for item in merged]
    if None in merged_spotify or len(set(merged_spotify)) != len(merged_spotify):
        raise ValueError("Merged catalogue Spotify IDs are missing or not unique.")
    return merged, len(overlap_ids), len(current) - len(overlap_ids), remapped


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
