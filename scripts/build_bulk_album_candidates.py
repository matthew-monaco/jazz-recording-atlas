#!/usr/bin/env python3
"""Build an album-centric candidate catalogue from MusicBrainz bulk evidence CSVs.

Input files are produced by jazz-recording-archive/scripts/export_musicbrainz_evidence.sh.
Outputs are research candidates only; they are never written to the public site catalogue.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def read_csv(directory: Path, stem: str) -> list[dict[str, str]]:
    path = directory / f"{stem}.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def year_date(row: dict[str, Any], prefix: str) -> str:
    year = str(row.get(prefix + "_year") or "").strip()
    month = str(row.get(prefix + "_month") or "").strip()
    day = str(row.get(prefix + "_day") or "").strip()
    if not year.isdigit() or len(year) != 4:
        return ""
    return year + (("-" + month.zfill(2)) if month.isdigit() else "") + (("-" + day.zfill(2)) if day.isdigit() else "")


def json_value(value: Any, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def person(row: dict[str, Any], name_key: str, mbid_key: str, birth_key: str = "birth_year",
           death_key: str = "death_year") -> dict[str, Any]:
    birth = str(row.get(birth_key) or "").strip()
    death = str(row.get(death_key) or "").strip()
    dates = f"{birth}-{death}" if birth and death else f"{birth}-" if birth else f"-{death}" if death else ""
    return {
        "name": str(row.get(name_key) or "").strip(),
        "musicbrainz_artist_id": str(row.get(mbid_key) or "").strip(),
        "birth_year": birth or None,
        "death_year": death or None,
        "life_dates": dates or None,
        "disambiguation": str(row.get("artist_disambiguation") or "").strip() or None,
    }


def unique_people(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = {}
    for row in rows:
        key = row.get("musicbrainz_artist_id") or (row.get("name") or "").casefold()
        if not key:
            continue
        if key not in result:
            result[key] = row
        else:
            current = result[key]
            current["instrument_candidates"] = list(dict.fromkeys(
                (current.get("instrument_candidates") or []) + (row.get("instrument_candidates") or [])
            ))
            if not current.get("life_dates") and row.get("life_dates"):
                current.update({k: row.get(k) for k in ("birth_year","death_year","life_dates")})
    return list(result.values())


def instrument_attributes(value: Any) -> list[str]:
    attrs = json_value(value, [])
    if not isinstance(attrs, list):
        return []
    return list(dict.fromkeys(
        str(x.get("attribute_name") or x.get("text_value") or "").strip()
        for x in attrs if isinstance(x, dict)
        and str(x.get("attribute_name") or x.get("text_value") or "").strip()
    ))


def missing_for_track(track: dict[str, Any]) -> list[dict[str, str]]:
    missing = []
    title = track.get("title") or "Untitled track"
    for field in ("title", "artist", "primary_release_title", "earliest_release_year", "duration_ms", "composer"):
        value = track.get(field)
        if field == "duration_ms":
            try:
                valid = int(value or 0) > 0
            except (TypeError, ValueError):
                valid = False
        elif field == "composer":
            valid = bool(value)
        else:
            valid = bool(str(value or "").strip())
        if not valid:
            missing.append({"track": title, "field": field})
    if not track.get("lyricists"):
        missing.append({"track": title, "field": "lyricist_status"})
    if not track.get("personnel_candidates"):
        missing.append({"track": title, "field": "personnel"})
    for role in ("composers", "lyricists", "personnel_candidates"):
        for p in track.get(role) or []:
            if p.get("name") and p.get("name").casefold() not in {"traditional", "anonymous"} and not p.get("life_dates"):
                missing.append({"track": title, "field": role + "_life_dates", "person": p["name"]})
            if role == "personnel_candidates" and not p.get("instrument_candidates"):
                missing.append({"track": title, "field": "personnel_instrument", "person": p.get("name") or "(unknown)"})
    return missing


def build_candidates(directory: Path) -> dict[str, Any]:
    core_rows = {r["recording_mbid"]: r for r in read_csv(directory, "musicbrainz_recording_core") if r.get("recording_mbid")}
    work_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in read_csv(directory, "musicbrainz_recording_work_credits"):
        work_rows[row.get("recording_mbid", "")].append(row)
    performer_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in read_csv(directory, "musicbrainz_recording_performers"):
        performer_rows[row.get("recording_mbid", "")].append(row)
    spotify_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in read_csv(directory, "musicbrainz_spotify_recording_links"):
        rid = row.get("recording_mbid") or row.get("musicbrainz_recording_mbid") or ""
        spotify_rows[rid].append(row)
    session_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in read_csv(directory, "musicbrainz_recording_session_context"):
        session_rows[row.get("recording_mbid", "")].append(row)
    direct_instrument_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in read_csv(directory, "musicbrainz_recording_instruments"):
        direct_instrument_rows[row.get("recording_mbid", "")].append(row)

    albums: dict[str, dict[str, Any]] = {}
    for appearance in read_csv(directory, "musicbrainz_recording_release_appearances"):
        group_id = str(appearance.get("release_group_mbid") or "").strip()
        if not group_id or str(appearance.get("release_group_primary_type") or "").casefold() != "album":
            continue
        rid = str(appearance.get("recording_mbid") or "").strip()
        if not rid:
            continue
        album = albums.setdefault(group_id, {
            "id": group_id,
            "title": str(appearance.get("release_group_title") or "").strip(),
            "artist": str(appearance.get("release_artist_credit") or "").strip(),
            "release_group_mbid": group_id,
            "releases": {},
            "tracks": {},
            "source": "MusicBrainz bulk core dump evidence",
        })
        release_id = str(appearance.get("release_mbid") or "").strip()
        release_date = year_date(appearance, "release_date") or year_date(appearance, "musicbrainz_release_first_release")
        release = album["releases"].setdefault(release_id, {
            "id": release_id, "title": appearance.get("release_title") or "",
            "date": release_date, "artist": appearance.get("release_artist_credit") or "",
            "label": appearance.get("label_name") or "",
            "catalog_number": appearance.get("catalog_number") or "",
            "tracks": [],
        })
        if release_date and (not release["date"] or release_date < release["date"]):
            release["date"] = release_date
        track = album["tracks"].setdefault(rid, {
            "recording_mbid": rid, "title": appearance.get("recording_title") or appearance.get("track_title_as_issued") or "",
            "artist": appearance.get("track_artist_credit") or "",
            "duration_ms": None, "primary_release_title": "", "earliest_release_year": "",
            "composer": [], "composers": [], "lyricists": [], "lyricist_status": "unknown",
            "personnel_candidates": [], "direct_instrument_candidates": [], "recording_date_candidates": [],
            "spotify_track_ids": [], "release_appearances": [],
        })
        track["release_appearances"].append({
            "release_id": release_id, "release_title": appearance.get("release_title") or "",
            "date": release_date, "disc": appearance.get("medium_position") or "",
            "position": appearance.get("track_position") or "", "label": appearance.get("label_name") or "",
        })
        release["tracks"].append((int(appearance.get("medium_position") or 0), int(appearance.get("track_position") or 0), rid))

    for album in albums.values():
        all_dates = [r["date"] for r in album["releases"].values() if r.get("date")]
        album["earliest_release_date_candidate"] = min(all_dates) if all_dates else ""
        album["earliest_release_year_candidate"] = album["earliest_release_date_candidate"][:4]
        primary = min(
            (r for r in album["releases"].values() if r.get("date")),
            key=lambda r: (r["date"], r["id"]), default=None
        )
        album["candidate_original_release"] = primary
        for rid, track in album["tracks"].items():
            core = core_rows.get(rid, {})
            track["duration_ms"] = core.get("recording_length_ms") or None
            track["artist"] = track["artist"] or core.get("artist_credit_name") or ""
            appearances = [x for x in track["release_appearances"] if x.get("date")]
            first = min(appearances, key=lambda x: (x["date"], x["release_id"]), default=None)
            if first:
                track["primary_release_title"] = first["release_title"]
                track["earliest_release_year"] = first["date"][:4]
            track["isrcs"] = [x for x in str(core.get("isrcs") or "").split(";") if x]
            for row in work_rows.get(rid, []):
                role = str(row.get("artist_work_role") or "").casefold()
                if role not in {"composer", "lyricist"} or not row.get("credited_artist_name"):
                    continue
                candidate = person(row, "credited_artist_name", "credited_artist_mbid")
                candidate["role"] = role
                candidate["work_title"] = row.get("work_title") or ""
                candidate["source_url"] = row.get("work_source_url") or row.get("musicbrainz_source_url") or ""
                track["composers" if role == "composer" else "lyricists"].append(candidate)
            track["composers"] = unique_people(track["composers"])
            track["lyricists"] = unique_people(track["lyricists"])
            track["composer"] = track["composers"]
            if track["lyricists"]:
                track["lyricist_status"] = "credited"
            for row in performer_rows.get(rid, []):
                relationship = str(row.get("relationship_type") or "").casefold()
                if not any(token in relationship for token in ("perform", "instrument", "vocal", "musician")):
                    continue
                candidate = person(row, "artist_name", "artist_mbid")
                candidate["relationship_type"] = row.get("relationship_type")
                candidate["instrument_candidates"] = instrument_attributes(row.get("relationship_attributes"))
                candidate["relationship_row_id"] = row.get("musicbrainz_relationship_row_id")
                candidate["source_url"] = row.get("musicbrainz_source_url") or ""
                track["personnel_candidates"].append(candidate)
            track["personnel_candidates"] = unique_people(track["personnel_candidates"])
            track["direct_instrument_candidates"] = [
                {"instrument_mbid":row.get("instrument_mbid"),"instrument":row.get("instrument_name"),
                 "relationship_type":row.get("relationship_type"),"relationship_row_id":row.get("musicbrainz_relationship_row_id"),
                 "source_url":row.get("musicbrainz_source_url")}
                for row in direct_instrument_rows.get(rid, []) if row.get("instrument_name")
            ]
            track["spotify_track_ids"] = list(dict.fromkeys(
                str(x.get("spotify_track_id") or x.get("spotify_url") or "").strip()
                for x in spotify_rows.get(rid, []) if x.get("spotify_track_id") or x.get("spotify_url")
            ))
            track["recording_date_candidates"] = [
                {k: row.get(k) for k in ("context_entity_type","context_entity_name","context_begin_year","context_begin_month","context_begin_day","relationship_type","context_source_url")}
                for row in session_rows.get(rid, []) if row.get("context_begin_year")
            ]
        if primary:
            ordered = []
            seen = set()
            for _, _, rid in sorted(primary["tracks"]):
                if rid in album["tracks"] and rid not in seen:
                    ordered.append(rid)
                    seen.add(rid)
            album["candidate_original_track_order"] = ordered
        else:
            album["candidate_original_track_order"] = []
        primary_ids = set(album["candidate_original_track_order"])
        bonus = [rid for rid, t in album["tracks"].items() if rid not in primary_ids]
        bonus.sort(key=lambda rid: min(
            ((x.get("date") or "9999", x.get("disc") or "0", x.get("position") or "0") for x in album["tracks"][rid]["release_appearances"]),
            default=("9999","0","0")
        ))
        album["candidate_bonus_track_order"] = bonus
        album["tracks"] = [album["tracks"][rid] for rid in album["candidate_original_track_order"] + bonus]
        missing = []
        if not album.get("title"): missing.append({"field":"album_title"})
        if not album.get("artist"): missing.append({"field":"album_artist"})
        if not album.get("earliest_release_year_candidate"): missing.append({"field":"album_earliest_release_year"})
        for track in album["tracks"]:
            missing.extend(missing_for_track(track))
        album["missing_requirement_count"] = len(missing)
        album["missing_requirements"] = missing
        album["candidate_track_count"] = len(album["tracks"])
        album["publication_ready"] = False
        album["publication_note"] = "Candidate evidence only. Full album research, identity/chronology review, and the Atlas publication validator are required."
        album["releases"] = sorted(album["releases"].values(), key=lambda r: (r.get("date") or "9999", r.get("id") or ""))
    result = sorted(albums.values(), key=lambda a: (a.get("missing_requirement_count", 0), a.get("title", "").casefold()))
    tiers: dict[str, int] = defaultdict(int)
    for album in result:
        tiers[str(album["missing_requirement_count"])] += 1
    return {
        "schema_version": 1,
        "source": "MusicBrainz official core dump via jazz-recording-archive evidence exports",
        "album_count": len(result),
        "completeness_tiers": dict(sorted(tiers.items(), key=lambda x: int(x[0]))),
        "albums": result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--output", default="data/rebuild/bulk-candidates.json")
    args = parser.parse_args()
    result = build_candidates(args.evidence_dir)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"album_count": result["album_count"], "completeness_tiers": result["completeness_tiers"], "output": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
