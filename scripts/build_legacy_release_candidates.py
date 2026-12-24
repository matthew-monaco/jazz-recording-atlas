#!/usr/bin/env python3
"""Build a broad, provisional release-candidate ranking from the archived Atlas recording shards.

These are MusicBrainz release editions, not verified release groups. The builder
never invents album-family links or claims that an observed tracklist is complete.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any


def mbid(record: dict[str, Any]) -> str:
    for item in record.get("externalIdentifiers") or []:
        if item.get("namespace") == "musicbrainz-recording":
            return str(item.get("value") or "")
    return ""


def people_for_work(record: dict[str, Any], role: str) -> list[dict[str, Any]]:
    found = []
    for work in record.get("works") or []:
        for credit in work.get("credits") or []:
            if str(credit.get("role") or "").casefold() == role:
                found.append({
                    "name": credit.get("name") or "",
                    "life_dates": credit.get("lifeDates") or "",
                    "person_id": credit.get("personId") or "",
                    "source_status": credit.get("sourceStatus") or "candidate",
                    "work": work.get("title") or "",
                })
    unique = {}
    for person in found:
        key = person["person_id"] or person["name"].casefold()
        if key:
            unique[key] = person
    return list(unique.values())


def personnel_for_record(record: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for credit in record.get("credits") or []:
        if str(credit.get("creditType") or "").casefold() != "performer":
            continue
        result.append({
            "name": credit.get("name") or "",
            "life_dates": credit.get("lifeDates") or "",
            "instruments": credit.get("instruments") or [],
            "person_id": credit.get("personId") or "",
            "source_status": credit.get("sourceStatus") or "candidate",
        })
    return result


def missing_for_track(track: dict[str, Any]) -> list[dict[str, str]]:
    missing = []
    title = track.get("title") or "Untitled track"
    for field in ("title", "duration_ms"):
        if not track.get(field):
            missing.append({"track": title, "field": field})
    composers = track.get("composers") or []
    lyricists = track.get("lyricists") or []
    personnel = track.get("personnel") or []
    if not composers:
        missing.append({"track": title, "field": "composer"})
    if not lyricists:
        missing.append({"track": title, "field": "lyricist_status"})
    if not personnel:
        missing.append({"track": title, "field": "personnel"})
    for role, people in (("composer", composers), ("lyricist", lyricists), ("personnel", personnel)):
        for person in people:
            name = str(person.get("name") or "").strip()
            if not person.get("life_dates") and name.casefold() not in {"traditional", "anonymous"}:
                missing.append({"track": title, "field": role + "_life_dates", "person": name or "(unnamed)"})
            if role == "personnel" and not person.get("instruments"):
                missing.append({"track": title, "field": "personnel_instrument", "person": name or "(unnamed)"})
    return missing


def build(shards: list[Path], minimum_tracks: int = 3) -> dict[str, Any]:
    releases: dict[str, dict[str, Any]] = {}
    source_recording_ids: set[str] = set()
    source_rows = 0
    for shard in sorted(shards):
        payload = json.loads(shard.read_text(encoding="utf-8"))
        source_rows += len(payload)
        for record in payload:
            recording_id = mbid(record)
            if recording_id:
                source_recording_ids.add(recording_id)
            if not recording_id:
                continue
            composers = people_for_work(record, "composer")
            lyricists = people_for_work(record, "lyricist")
            personnel = personnel_for_record(record)
            artist_credits = record.get("artistCredits") or []
            track_artist = "; ".join(x.get("name", "") for x in artist_credits if x.get("name"))
            duration = record.get("durationSeconds")
            try:
                duration_ms = int(float(duration) * 1000) if duration else None
            except (TypeError, ValueError):
                duration_ms = None
            earliest = ((record.get("earliestReleaseDate") or {}).get("value") or "")
            for appearance in record.get("releaseAppearances") or []:
                release_id = str(appearance.get("releaseId") or "")
                if not release_id:
                    continue
                album = releases.setdefault(release_id, {
                    "id": release_id, "title": appearance.get("title") or "",
                    "artist": "; ".join(x.get("name", "") for x in appearance.get("artistCredits") or [] if x.get("name")),
                    "dates": set(), "formats": set(), "labels": set(), "tracks": {},
                })
                if appearance.get("date"):
                    album["dates"].add(str(appearance["date"]))
                if appearance.get("format"):
                    album["formats"].add(str(appearance["format"]))
                if appearance.get("label"):
                    album["labels"].add(str(appearance["label"]))
                album["tracks"].setdefault(recording_id, {
                    "recording_mbid": recording_id,
                    "title": appearance.get("trackTitle") or record.get("title") or "",
                    "artist": track_artist,
                    "duration_ms": duration_ms,
                    "earliest_release_year": earliest[:4] if len(earliest) >= 4 else "",
                    "composers": composers,
                    "lyricists": lyricists,
                    "personnel": personnel,
                    "disc_number": appearance.get("discNumber"),
                    "track_number": appearance.get("trackNumber"),
                    "source_status": "candidate",
                })
    candidates = []
    for album in releases.values():
        tracks = list(album["tracks"].values())
        artist = album.get("artist") or ""
        if len(tracks) < minimum_tracks or not album.get("title") or not artist:
            continue
        if re.search(r"\bvarious artists\b", artist, re.I):
            continue
        missing = []
        for track in tracks:
            missing.extend(missing_for_track(track))
        dates = sorted(album["dates"])
        # Edition dates are candidates only. The Atlas requires a verified
        # earliest accepted/original issue year, which this dump cannot prove.
        missing.append({"track": album["title"], "field": "verified_original_release_year"})
        required_slots = 3 + 5 * len(tracks)
        for track in tracks:
            for role, people in (("composer", track.get("composers") or []),
                                 ("lyricist", track.get("lyricists") or []),
                                 ("personnel", track.get("personnel") or [])):
                for person in people:
                    name = str(person.get("name") or "").strip()
                    if name.casefold() not in {"traditional", "anonymous"}:
                        required_slots += 1
                    if role == "personnel":
                        required_slots += 1
        by_disc: dict[str, set[int]] = defaultdict(set)
        position_unknown = False
        for track in tracks:
            disc, number = track.get("disc_number"), track.get("track_number")
            try:
                by_disc[str(disc or 1)].add(int(number))
            except (TypeError, ValueError):
                position_unknown = True
        gaps = []
        for disc, positions in by_disc.items():
            if positions:
                gaps.extend({"disc": disc, "position": n} for n in range(min(positions), max(positions) + 1) if n not in positions)
        missing_tracks = len(gaps)
        coverage = "incomplete" if missing_tracks else "unknown"
        # Keep the review unit album-first: every observed recording, its credits,
        # position, and its own missing requirements travel inside the album record.
        for track in tracks:
            track["missing_requirements"] = missing_for_track(track)
        candidates.append({
            "id": album["id"], "title": album["title"], "artist": artist,
            "review_unit": "album",
            "source_type": "legacy_musicbrainz_release_candidate",
            "candidate_type": "release_edition_not_verified_release_group",
            "track_count": len(tracks),
            "track_coverage_status": coverage,
            "expected_track_count": None,
            "missing_track_count": missing_tracks if missing_tracks else None,
            "track_position_gaps": gaps,
            "track_position_data_incomplete": position_unknown,
            "missing_requirement_count": len(missing),
            "required_slot_count": required_slots,
            "completion_percent": round(100 * (required_slots - len(missing)) / required_slots, 2) if required_slots else 0.0,
            "publishable_by_metadata": False,
            "missing_field_counts": dict(sorted({field: sum(1 for item in missing if item["field"] == field) for field in {item["field"] for item in missing}}.items())),
            "missing": missing,
            "tracks": sorted(tracks, key=lambda track: (
                int(track.get("disc_number") or 1) if str(track.get("disc_number") or "1").isdigit() else 1,
                int(track.get("track_number") or 0) if str(track.get("track_number") or "0").isdigit() else 0,
                track.get("title", "").casefold(),
                track.get("recording_mbid", ""),
            )),
            "candidate_release_dates": dates,
            "candidate_release_year": min((d[:4] for d in dates if len(d) >= 4), default=""),
            "original_release_year_status": "unverified_candidate_dates_only" if dates else "missing",
            "required_original_release_year_verified": False,
            "formats": sorted(album["formats"]),
            "labels": sorted(album["labels"]),
            "chronology_status": "release_edition_only_requires_release_group_family_and_original_issue_verification",
        })
    candidates.sort(key=lambda x: (x["track_coverage_status"] != "unknown", x["missing_requirement_count"], -x["completion_percent"], x["title"].casefold(), x["id"]))
    family_keys = {
        (re.sub(r"\s+", " ", unicodedata.normalize("NFKC", item["title"]).casefold()).strip(),
         re.sub(r"\s+", " ", unicodedata.normalize("NFKC", item["artist"]).casefold()).strip())
        for item in candidates
    }
    missing_totals: dict[str, int] = defaultdict(int)
    coverage_totals: dict[str, int] = defaultdict(int)
    for candidate in candidates:
        coverage_totals[candidate["track_coverage_status"]] += 1
        for field, count in candidate["missing_field_counts"].items():
            missing_totals[field] += count
    return {
        "schema_version": 1,
        "source_shard_count": len(shards),
        "source_record_rows": source_rows,
        "unique_source_recordings": len(source_recording_ids),
        "coverage_counts": dict(sorted(coverage_totals.items())),
        "missing_requirement_totals": dict(sorted(missing_totals.items())),
        "source": "archive/catalog-pre-pilot/recordings-*.json",
        "candidate_count": len(candidates),
        "provisional_exact_title_artist_family_count": len(family_keys),
        "minimum_observed_recordings_per_release": minimum_tracks,
        "scope_note": "Ranks every qualifying release edition found in all supplied recording shards. Exact normalized title+artist buckets are possible families, not verified MusicBrainz release groups. No expected total track count is inferred. Internal disc/track-number gaps are flagged. Edition dates are candidates only; every release still lacks verified earliest accepted/original issue-year evidence. Requirement slots count track title, duration, composer, lyricist status, track-specific personnel, every applicable person life-date, every performer instrument, and the album's verified original release year. No metadata is inferred beyond supplied evidence.",
        "candidates": candidates,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shards-dir", type=Path, default=Path("archive/catalog-pre-pilot"))
    parser.add_argument("--minimum-tracks", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("data/rebuild/legacy-release-candidates.json"))
    parser.add_argument("--csv-output", type=Path, default=Path("data/rebuild/legacy-release-candidates.csv"))
    args = parser.parse_args()
    result = build(list(args.shards_dir.glob("recordings-*.json")), args.minimum_tracks)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result["candidates"].sort(key=lambda x: (
        x["track_coverage_status"] != "unknown",
        x["missing_requirement_count"],
        -x["completion_percent"],
        x["title"].casefold(),
        x["id"],
    ))
    result["ranked_candidates"] = [
        {"rank": i, **candidate} for i, candidate in enumerate(result["candidates"], 1)
    ]
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.csv_output.parent.mkdir(parents=True, exist_ok=True)
    columns = ["rank", "id", "title", "artist", "candidate_release_year", "track_count",
               "track_coverage_status", "missing_track_count", "missing_requirement_count",
               "required_slot_count", "completion_percent", "missing_field_counts"]
    with args.csv_output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in result["ranked_candidates"]:
            writer.writerow({key: json.dumps(row.get(key), ensure_ascii=False) if key == "missing_field_counts" else row.get(key, "") for key in columns})
    print(json.dumps({
        "source_shards": result["source_shard_count"],
        "source_record_rows": result["source_record_rows"],
        "unique_source_recordings": result["unique_source_recordings"],
        "candidate_count": result["candidate_count"],
        "coverage_counts": result["coverage_counts"],
        "missing_requirement_totals": result["missing_requirement_totals"],
        "json_output": str(args.output),
        "csv_output": str(args.csv_output),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
