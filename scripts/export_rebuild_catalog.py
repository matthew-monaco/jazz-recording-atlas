#!/usr/bin/env python3
"""Export complete recording-first research reports to the static site catalogue."""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ALLOWED_TRACK_FLAGS={"incomplete","false_start","spoken_intro","spoken_only"}
SPOTIFY_ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")
YEAR_RE = re.compile(r"^\d{4}$")


def text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def instrument_names(value: Any, _depth: int = 0) -> list[str]:
    """Extract display names without ever stringifying relationship objects."""
    if _depth > 8:
        return []
    if isinstance(value, str):
        name = value.strip()
        return [name] if name and name != "[object Object]" else []
    if isinstance(value, list):
        return list(dict.fromkeys(
            name for item in value for name in instrument_names(item, _depth + 1)
        ))
    if not isinstance(value, dict):
        return []
    names = []
    for key in (
        "name", "label", "title", "display_name", "displayName",
        "instrument", "instrument_name", "instrumentName", "value", "text",
        "term", "entity", "type",
    ):
        names.extend(instrument_names(value.get(key), _depth + 1))
    return list(dict.fromkeys(name for name in names if name))


def people(values: Any, personnel: bool = False) -> list[dict[str, Any]] | str:
    if isinstance(values, str):
        return values.strip()
    if isinstance(values, dict):
        values = [values]
    out = []
    for item in values or []:
        if isinstance(item, str):
            out.append({"name": item, "lifeDates": None, "instruments": []})
            continue
        if not isinstance(item, dict):
            continue
        instruments = item.get("instruments") or ([item["instrument"]] if item.get("instrument") else [])
        out.append({
            "name": text(item.get("name")),
            "lifeDates": text(item.get("life_dates")) or None,
            "wikidataId": item.get("wikidata_id"),
            "musicbrainzId": item.get("mbid"),
            "instruments": instrument_names(instruments) if personnel else [],
        })
    return out


def artist_names(track: dict[str, Any]) -> list[str]:
    names = []
    for credit in track.get("artist_credits") or []:
        if isinstance(credit, str):
            name = credit
        elif isinstance(credit, dict):
            artist = credit.get("artist") or {}
            name = credit.get("name") or artist.get("name") or ""
        else:
            name = ""
        if text(name) and text(name) not in names:
            names.append(text(name))
    if not names and text(track.get("artist")):
        names = [text(track["artist"])]
    return names


def appearance_list(track: dict[str, Any]) -> list[dict[str, Any]]:
    primary_title = text(track.get("primary_release_title")).casefold()
    primary_year = text(track.get("earliest_release_year"))
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for item in track.get("release_appearances") or []:
        if not isinstance(item, dict):
            continue
        title = text(item.get("title"))
        date = text(item.get("date"))
        year = text(item.get("year")) or (date[:4] if len(date) >= 4 else "")
        if not title or not YEAR_RE.fullmatch(year):
            continue
        if title.casefold() == primary_title and year == primary_year:
            continue
        key = (title.casefold(), year)
        clean = {
            "releaseId": item.get("release_id"),
            "title": title,
            "date": date or year,
            "year": year,
            "editionType": item.get("edition_type"),
            "discNumber": item.get("disc_number"),
            "trackNumber": item.get("track_number"),
            "format": item.get("format"),
            "label": item.get("label"),
            "catalogNumber": item.get("catalog_number"),
        }
        previous = grouped.get(key)
        if previous is None or clean["date"] < previous["date"]:
            grouped[key] = clean
    return sorted(grouped.values(), key=lambda x: (x["year"], x["date"], x["title"].casefold()))


def validate_report(report: dict[str, Any]) -> list[str]:
    errors = []
    if report.get("publication_ready") is not True:
        errors.append("report is not publication-ready")
    if report.get("release_history", {}).get("duplicate_candidates"):
        errors.append("unresolved duplicate recording candidates remain")
    album = report.get("album") or {}
    if not text(album.get("title")):
        errors.append("album is missing its title")
    if not text(album.get("artist")):
        errors.append("album is missing its artist")
    expected = album.get("expected_total_tracks")
    tracks = report.get("tracks") or []
    if expected is not None and len(tracks) != int(expected):
        errors.append(f"expected {expected} album tracks, found {len(tracks)}")
    flag_overrides=album.get("track_flag_overrides") or {}
    for index, track in enumerate(tracks, 1):
        prefix = f"track {index} ({track.get('title') or 'untitled'})"
        flags=track.get("flags") or flag_overrides.get(track.get("title")) or flag_overrides.get(track.get("recording_mbid")) or []
        if isinstance(flags,str):
            flags=[flags]
        invalid_flags=set(flags)-ALLOWED_TRACK_FLAGS
        if invalid_flags:
            errors.append(f"{prefix}: invalid track flags {sorted(invalid_flags)}")
        if not text(track.get("recording_mbid")):
            errors.append(f"{prefix}: missing recording MBID")
        if not text(track.get("title")):
            errors.append(f"{prefix}: missing title")
        if not text(track.get("artist")):
            errors.append(f"{prefix}: missing artist")
        if not text(track.get("primary_release_title")):
            errors.append(f"{prefix}: missing primary release title")
        if not YEAR_RE.fullmatch(text(track.get("earliest_release_year"))):
            errors.append(f"{prefix}: missing/invalid earliest release year")
        composer = track.get("composer")
        lyricists=track.get("lyricist") or []
        lyricist_status=text(track.get("lyricist_status")).casefold()
        if not lyricists and lyricist_status not in {"instrumental","no_lyrics","no_lyricist","not_applicable","confirmed_none"}:
            errors.append(f"{prefix}: lyricist status is unknown; confirm lyricist or document instrumental/no-lyrics status")
        variant=str(track.get("variant") or "").casefold()
        explicitly_not_composed=(track.get("composer_status")=="not_a_composition"
            and bool(track.get("composer_note")))
        if (not composer or composer == "not found yet") and not explicitly_not_composed:
            errors.append(f"{prefix}: missing composer")
        personnel = track.get("personnel")
        if not personnel or personnel == "not found yet":
            errors.append(f"{prefix}: missing track-specific personnel")
        for role in ("composer", "lyricist", "personnel"):
            people_value = track.get(role) or []
            if isinstance(people_value, dict):
                people_value = [people_value]
            if isinstance(people_value, list):
                for person in people_value:
                    if not isinstance(person, dict):
                        errors.append(f"{prefix}: invalid {role} person entry")
                        continue
                    person_name = text(person.get("name")).casefold()
                    if not person_name:
                        errors.append(f"{prefix}: missing person name for {role}")
                    if person_name not in {"traditional", "anonymous"} and not text(person.get("life_dates")):
                        errors.append(f"{prefix}: missing life dates for {role} {person.get('name')}")
                    if role == "personnel" and not instrument_names(person.get("instruments") or person.get("instrument")):
                        errors.append(f"{prefix}: missing instrument for personnel {person.get('name')}")
        try:
            if int(track.get("duration_ms") or 0) <= 0:
                errors.append(f"{prefix}: missing/invalid duration")
        except (TypeError, ValueError):
            errors.append(f"{prefix}: invalid duration")
    return errors


def normalize_recording(track: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": text(track.get("recording_mbid")),
        "title": text(track.get("title")),
        "compositionKey": text(track.get("composition_key")),
        "variantLabel": text(track.get("variant")) or None,
        "artist": text(track.get("artist")),
        "artistNames": artist_names(track),
        "artistCredits": track.get("artist_credits") or [],
        "primaryReleaseTitle": text(track.get("primary_release_title")),
        "earliestReleaseYear": text(track.get("earliest_release_year")),
        "primaryReleaseDate": text(track.get("primary_release_date")),
        "composer": people(track.get("composer")),
        "composerStatus": track.get("composer_status") or None,
        "composerNote": text(track.get("composer_note")) or None,
        "lyricist": people(track.get("lyricist")),
        "lyricistStatus": track.get("lyricist_status") or None,
        "durationMs": int(track.get("duration_ms") or 0),
        "personnel": people(track.get("personnel"), personnel=True),
        "personnelStatus": track.get("personnel_status") or None,
        "personnelNote": text(track.get("personnel_note")) or None,
        "recordingDate": text(track.get("recording_date")) or "not found yet",
        "spotifyTrackId": text(track.get("spotify_track_id")) if SPOTIFY_ID_RE.fullmatch(text(track.get("spotify_track_id"))) else "",
        "releaseAppearances": appearance_list(track),
        "producer": track.get("producer") or track.get("producers") or [],
        "label": track.get("label") or track.get("labels") or [],
        "isrcs": track.get("isrcs") or [],
        "sources": track.get("sources") or [],
        "other": track.get("other") or {},
    }


def merge_recording(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    for field in ("title", "compositionKey", "variantLabel", "artist", "primaryReleaseTitle",
                  "earliestReleaseYear", "primaryReleaseDate", "recordingDate", "spotifyTrackId"):
        if not existing.get(field) and incoming.get(field):
            existing[field] = incoming[field]
    # Review decisions can correct stale catalogue status. Never let a previously
    # unassigned personnel flag survive after a new, source-backed track roster.
    if incoming.get("composerStatus") == "not_a_composition":
        existing["composerStatus"] = incoming["composerStatus"]
        if incoming.get("composerNote"):
            existing["composerNote"] = incoming["composerNote"]
    if incoming.get("lyricistStatus") in {"credited", "instrumental", "no_lyrics", "no_lyricist", "not_applicable", "confirmed_none"}:
        existing["lyricistStatus"] = incoming["lyricistStatus"]
    if incoming.get("personnelStatus") == "credited":
        existing["personnelStatus"] = "credited"
        existing.pop("personnelNote", None)
    elif not existing.get("personnelStatus") and incoming.get("personnelStatus"):
        existing["personnelStatus"] = incoming["personnelStatus"]
    if incoming.get("personnelNote") and incoming.get("personnelStatus") != "credited":
        existing["personnelNote"] = incoming["personnelNote"]
    try:
        if int(incoming.get("earliestReleaseYear") or 9999) < int(existing.get("earliestReleaseYear") or 9999):
            existing["earliestReleaseYear"] = incoming["earliestReleaseYear"]
            existing["primaryReleaseTitle"] = incoming["primaryReleaseTitle"]
            existing["primaryReleaseDate"] = incoming.get("primaryReleaseDate")
    except (TypeError, ValueError):
        pass
    for field in ("artistNames", "artistCredits", "composer", "lyricist", "personnel",
                  "releaseAppearances", "producer", "label", "isrcs", "sources"):
        current = existing.get(field) or []
        additions = incoming.get(field) or []
        if not isinstance(current, list) or not isinstance(additions, list):
            if not current and additions:
                existing[field] = additions
            continue
        if field == "releaseAppearances":
            seen = {(text(x.get("title")).casefold(), text(x.get("year"))) for x in current if isinstance(x, dict)}
            for item in additions:
                key = (text(item.get("title")).casefold(), text(item.get("year"))) if isinstance(item, dict) else None
                if key and key not in seen:
                    current.append(item); seen.add(key)
        elif field == "sources":
            seen = {(text(x.get("field")), text(x.get("url")), text(x.get("source"))) for x in current if isinstance(x, dict)}
            for item in additions:
                key = (text(item.get("field")), text(item.get("url")), text(item.get("source"))) if isinstance(item, dict) else None
                if key and key not in seen:
                    current.append(item); seen.add(key)
        else:
            seen = {text(x.get("name")) if isinstance(x, dict) else text(x) for x in current}
            for item in additions:
                key = text(item.get("name")) if isinstance(item, dict) else text(item)
                if key and key not in seen:
                    current.append(item); seen.add(key)
        existing[field] = current
    if not existing.get("durationMs") and incoming.get("durationMs"):
        existing["durationMs"] = incoming["durationMs"]
    return existing


def build_catalog(reports: list[dict[str, Any]], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    catalog = existing or {"schemaVersion": 1, "albums": [], "recordings": []}
    recordings = {x["id"]: x for x in catalog.get("recordings", []) if x.get("id")}
    albums = {x["id"]: x for x in catalog.get("albums", []) if x.get("id")}
    for report in reports:
        errors = validate_report(report)
        if errors:
            raise ValueError("; ".join(errors))
        album_info = report.get("album") or {}
        original_release = report.get("original_release") or {}
        album_id = text(album_info.get("id")) or text(original_release.get("release_group_id"))
        if not album_id:
            raise ValueError("album is missing a stable ID")
        date = text(original_release.get("date"))
        original_year = date[:4] if len(date) >= 4 else ""
        if not YEAR_RE.fullmatch(original_year):
            first_tracks = report.get("tracks") or []
            original_year = text(first_tracks[0].get("earliest_release_year")) if first_tracks else ""
        album = {
            "id": album_id,
            "title": text(album_info.get("title")),
            "artist": text(album_info.get("artist")),
            "originalReleaseId": text(original_release.get("id")) or text(report.get("musicbrainz_release_id")),
            "originalReleaseTitle": text(original_release.get("title")) or text(album_info.get("title")),
            "originalReleaseDate": date,
            "originalReleaseYear": original_year,
            "releaseGroupId": text(original_release.get("release_group_id")) or text(album_info.get("musicbrainz_release_group_id")),
            "originalTrackCount": int(report.get("original_track_count") or 0),
            "displayNote": text(album_info.get("display_note")) or None,
            "tracklist": [],
            "sourceUrl": text(album_info.get("official_metadata_url")) or None,
        }
        for position, track in enumerate(report.get("tracks") or [], 1):
            recording = normalize_recording(track)
            existing_recording = recordings.get(recording["id"])
            if existing_recording:
                recordings[recording["id"]] = merge_recording(existing_recording, recording)
            else:
                recordings[recording["id"]] = recording
            entry={
                "recordingId": recording["id"],
                "position": position,
                "isBonus": bool(track.get("is_bonus")),
                "fromReleaseLabel": text(track.get("from_release_label")) or None,
            }
            flag_overrides=album_info.get("track_flag_overrides") or {}
            flags=track.get("flags") or flag_overrides.get(track.get("title")) or flag_overrides.get(recording["id"]) or []
            if isinstance(flags,str):
                flags=[flags]
            if flags:
                entry["flags"]=sorted(set(str(flag) for flag in flags))
            album["tracklist"].append(entry)
        albums[album_id] = album
    return {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "albums": sorted(albums.values(), key=lambda x: (x.get("originalReleaseYear") or "9999", x.get("title", "").casefold())),
        "recordings": sorted(recordings.values(), key=lambda x: (x.get("title") or "").casefold()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="append", required=True, help="Research JSON report; may be repeated")
    parser.add_argument("--output", default="src/atlas-catalog.json")
    parser.add_argument("--archive-output", default="data/rebuild/published/catalog.json")
    args = parser.parse_args()
    output = Path(args.output)
    existing = json.loads(output.read_text(encoding="utf-8")) if output.exists() else None
    reports = [json.loads(Path(path).read_text(encoding="utf-8")) for path in args.report]
    catalog = build_catalog(reports, existing)
    payload = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(payload, encoding="utf-8")
    archive = Path(args.archive_output)
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text(payload, encoding="utf-8")
    print(json.dumps({"albums": len(catalog["albums"]), "recordings": len(catalog["recordings"]),
                      "output": str(output), "archive_output": str(archive)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
