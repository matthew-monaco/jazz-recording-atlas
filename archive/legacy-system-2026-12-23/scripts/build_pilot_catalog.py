#!/usr/bin/env python3
"""Build a clean, isolated catalogue from the approved original-album pilot."""
from __future__ import annotations

import argparse
import json
import re
import random
import sqlite3
import requests
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingest_musicbrainz import (
    MusicBrainzClient, SOURCE_ID, stable_id,
    import_recording_artist_credits, import_work_relationships, import_recording_personnel_relationships, import_recording_session_relationships,
)
from scripts.ingest_release_history import import_release_appearance


def import_manifest_duration_override(
    db: sqlite3.Connection, recording_id: str, album: dict[str, Any],
    track_title: str, override: dict[str, Any],
) -> None:
    """Apply a source-backed duration correction for a specific original recording."""
    duration_ms = int(override["duration_ms"])
    if duration_ms <= 0:
        raise ValueError(f"{album['album']} / {track_title}: duration override must be positive.")
    source_id = str(override["source_id"]).strip()
    source_name = str(override["source_name"]).strip()
    source_url = str(override["source_url"]).strip()
    source_locator = str(override["source_locator"]).strip()
    if not all((source_id, source_name, source_url, source_locator)):
        raise ValueError(f"{album['album']} / {track_title}: incomplete duration override provenance.")
    source_type = str(override.get("source_type") or "official_site")
    if source_type not in {"database", "discography", "publication", "label_catalog", "official_site", "other"}:
        source_type = "other"
    db.execute(
        """INSERT OR IGNORE INTO source
           (id,name,source_type,url,attribution_text,notes)
           VALUES(?,?,?,?,?,?)""",
        (source_id, source_name, source_type, source_url,
         str(override.get("attribution_text") or source_name),
         str(override.get("source_notes") or "Track-specific duration evidence supplied in the approved album manifest.")),
    )
    db.execute("UPDATE recording SET duration_ms=? WHERE id=?", (duration_ms, recording_id))
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
           (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
            source_locator,confidence,assertion_status,notes)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (stable_id("duration-override", f"{recording_id}:{source_id}"),
         "recording", recording_id, "duration_ms", str(duration_ms), source_id, source_url,
         source_locator, "high", "accepted",
         str(override.get("notes") or "Track-specific duration corrected from an authoritative album track listing.")),
    )


def import_manifest_composer_override(
    db: sqlite3.Connection, recording_id: str, album: dict[str, Any],
    track_title: str, override: dict[str, Any] | list[dict[str, Any]],
) -> None:
    """Import track-specific composer/lyricist assertions with explicit provenance."""
    overrides = override if isinstance(override, list) else [override]
    work_id = stable_id("manifest-work", f"{album['album']}:{track_title}")
    db.execute(
        """INSERT OR IGNORE INTO musical_work(id,canonical_title,work_type,notes)
           VALUES(?,?,?,?)""",
        (work_id, track_title, "composition",
         f"Track-specific work record sourced from the approved album manifest; no MusicBrainz work ID asserted."),
    )
    db.execute(
        """INSERT OR IGNORE INTO recording_work(recording_id,work_id,work_order,relationship)
           VALUES(?,?,1,'performance')""",
        (recording_id, work_id),
    )

    for item in overrides:
        person_name = str(item.get("composer") or item.get("person") or item.get("name") or "").strip()
        person_mbid = str(item.get("composer_musicbrainz_id") or item.get("musicbrainz_id") or "").strip()
        role = str(item.get("role") or "composer").strip().casefold()
        source_id = str(item.get("source_id") or "").strip()
        source_name = str(item.get("source_name") or "").strip()
        source_url = str(item.get("source_url") or "").strip()
        source_locator = str(item.get("source_locator") or "").strip()
        if role not in {"composer", "lyricist"}:
            raise ValueError(f"{album['album']} / {track_title}: unsupported work-credit role {role!r}")
        if not all((person_name, source_id, source_name, source_url, source_locator)):
            raise ValueError(f"{album['album']} / {track_title}: incomplete work-credit provenance")

        source_type = str(item.get("source_type") or "publication")
        if source_type not in {"database", "discography", "publication", "label_catalog", "official_site", "other"}:
            source_type = "publication"
        db.execute(
            """INSERT OR IGNORE INTO source
               (id,name,source_type,url,attribution_text,notes)
               VALUES(?,?,?,?,?,?)""",
            (source_id, source_name, source_type, source_url,
             str(item.get("attribution_text") or source_name),
             str(item.get("source_notes") or "Track-specific work-credit evidence supplied in the approved album manifest.")),
        )

        existing_person = None
        if person_mbid:
            existing_person = db.execute(
                "SELECT id,musicbrainz_id FROM person WHERE musicbrainz_id=? LIMIT 1",
                (person_mbid,),
            ).fetchone()
        if existing_person is None:
            existing_person = db.execute(
                "SELECT id,musicbrainz_id FROM person WHERE lower(canonical_name)=lower(?) ORDER BY id LIMIT 1",
                (person_name,),
            ).fetchone()
        if existing_person is not None:
            person_id = str(existing_person[0])
            existing_mbid = str(existing_person[1] or "")
            if person_mbid and existing_mbid and existing_mbid != person_mbid:
                raise ValueError(
                    f"{album['album']} / {track_title}: person {person_name!r} has a conflicting MusicBrainz artist ID."
                )
            if person_mbid and not existing_mbid:
                db.execute("UPDATE person SET musicbrainz_id=? WHERE id=?", (person_mbid, person_id))
        else:
            person_id = stable_id("person", person_mbid) if person_mbid else stable_id("person-name", norm(person_name))
            db.execute(
                "INSERT OR IGNORE INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",
                (person_id, person_name, person_mbid or None),
            )
        if person_mbid:
            db.execute(
                """INSERT OR IGNORE INTO external_identifier
                   (id,entity_type,entity_id,namespace,external_id,source_id)
                   VALUES(?,?,?,?,?,?)""",
                (stable_id("person-xid", person_mbid), "person", person_id,
                 "musicbrainz-artist", person_mbid, SOURCE_ID),
            )
        db.execute(
            """INSERT OR IGNORE INTO work_credit(id,work_id,person_id,role,source_status)
               VALUES(?,?,?,?, 'verified')""",
            (stable_id("work-credit", f"{work_id}:{person_id}:{role}"),
             work_id, person_id, role),
        )
        db.execute(
            """INSERT OR IGNORE INTO source_assertion
               (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                source_locator,confidence,assertion_status,notes)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (stable_id("work-credit-override", f"{work_id}:{person_id}:{role}"),
             "work", work_id, role, person_name, source_id, source_url,
             source_locator, "high", "accepted",
             str(item.get("notes") or f"Explicit track-specific {role} credit; accepted for this recording only.")),
        )


def live_release_title(title):
    value=norm(title)
    # This is a specifically known live soundtrack title, not a generic
    # substring heuristic: the 1992 Jazz on a Summer's Day issue contains
    # performances from the 1958 Newport Jazz Festival.
    known_live_release_titles={"jazz on a summer s day"}
    markers=("at newport","newport jazz festival",
             "at the village vanguard","village vanguard","at carnegie hall",
             "at the lighthouse","at the half note")
    return value in known_live_release_titles or bool(re.search(r"\blive\b",value)) or any(marker in value for marker in markers)


def norm(value: str | None) -> str:
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def release_title_matches(release: dict[str, Any], album: dict[str, Any]) -> bool:
    accepted = {norm(album["album"])}
    accepted.update(norm(x) for x in album.get("musicbrainz_title_aliases", []))
    accepted.update(norm(x) for x in album.get("musicbrainz_release_title_aliases", []))
    accepted.update(norm(x) for x in album.get("release_title_aliases", []))
    return norm(release.get("title")) in accepted


def release_artist_names(credits: list[dict[str, Any]]) -> list[str]:
    return [
        str((item.get("artist") or {}).get("name") or item.get("name") or "").strip()
        for item in credits or []
    ]


def lookup_release(client: MusicBrainzClient, mbid: str) -> dict[str, Any]:
    """Use MusicBrainz release lookup with the same retry discipline as the shared client."""
    for attempt in range(client.max_retries + 1):
        wait = client.pause - (time.monotonic() - client.last_request)
        if wait > 0:
            time.sleep(wait)
        response = None
        try:
            response = client.session.get(
                "https://musicbrainz.org/ws/2/release/" + mbid,
                params={"inc": "recordings+media+labels+artist-credits+recording-level-rels+work-rels+work-level-rels+artist-rels", "fmt": "json"},
                timeout=45,
            )
            client.last_request = time.monotonic()
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= client.max_retries:
                    response.raise_for_status()
                retry_after = client._retry_after(response)
                delay = retry_after if retry_after is not None else min(60.0, 2.0 ** attempt)
                time.sleep(max(client.pause, delay) + random.uniform(0, 0.25))
                continue
            response.raise_for_status()
            return response.json()
        except (requests.ConnectionError, requests.Timeout):
            client.last_request = time.monotonic()
            if attempt >= client.max_retries:
                raise
            time.sleep(max(client.pause, min(60.0, 2.0 ** attempt)) + random.uniform(0, 0.25))
    raise RuntimeError("MusicBrainz release lookup retry loop exited unexpectedly")

def lookup_entity(client: MusicBrainzClient, entity: str, mbid: str, includes: str,
                  optional: bool = False) -> dict[str, Any]:
    """Look up one MusicBrainz entity with retry/backoff and API rate limiting.

    Recording-level relationships are enrichment, not a prerequisite for
    identifying the release track. On transient service failures, return the
    recording identity and let the next source tier supply performer/session data.
    Release lookups remain required and fail closed.
    """
    attempts = min(client.max_retries + 1, 2) if optional else client.max_retries + 1
    timeout = 10 if optional else 45
    for attempt in range(attempts):
        wait = client.pause - (time.monotonic() - client.last_request)
        if wait > 0:
            time.sleep(wait)
        response = None
        try:
            response = client.session.get(
                "https://musicbrainz.org/ws/2/" + entity + "/" + mbid,
                params={"inc": includes.replace("+", " "), "fmt": "json"},
                timeout=timeout,
            )
            client.last_request = time.monotonic()
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= attempts - 1:
                    if optional:
                        print(f"MusicBrainz {entity} relationship lookup deferred for {mbid}: HTTP {response.status_code}; continuing with lower-tier sources.")
                        return {"id": mbid}
                    response.raise_for_status()
                retry_after = client._retry_after(response)
                # Required release lookups deserve the same long backoff as the
                # shared MusicBrainz client. A sustained 503 should fail closed,
                # but avoid exhausting retries in a short burst during an outage.
                retry_cap = 5.0 if optional else 60.0
                delay = retry_after if retry_after is not None else min(retry_cap, 2.0 ** attempt)
                time.sleep(max(client.pause, delay) + random.uniform(0, 0.25))
                continue
            response.raise_for_status()
            return response.json()
        except (requests.ConnectionError, requests.Timeout) as exc:
            client.last_request = time.monotonic()
            if attempt >= attempts - 1:
                if optional:
                    print(f"MusicBrainz {entity} relationship lookup deferred for {mbid}: {exc}; continuing with lower-tier sources.")
                    return {"id": mbid}
                raise
            time.sleep(max(client.pause, min(30.0, 2.0 ** attempt)) + random.uniform(0, 0.25))
    if optional:
        return {"id": mbid}
    raise RuntimeError("MusicBrainz entity lookup retry loop exited unexpectedly")


def verify_studio_recording_identity(
    client: MusicBrainzClient, recording: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    """Reject a MusicBrainz recording ID if its release history includes live performances.

    A same-title live performance is a different recording from the studio-album
    take. If release history cannot be checked, keep the album track provisional
    rather than silently assigning an unverified external recording ID.
    """
    mbid = str(recording.get("id") or "")
    if not mbid:
        return None, "MusicBrainz recording candidate has no stable MBID."
    detail = lookup_entity(client, "recording", mbid, "releases", optional=True)
    if "releases" not in detail:
        return None, "Could not validate the candidate recording's release history; retained a provisional original-album identity."
    live_titles = [
        str(release.get("title") or "")
        for release in detail.get("releases", []) or []
        if live_release_title(release.get("title") or "")
    ]
    if live_titles:
        return None, (
            "MusicBrainz recording ID is also attached to live release(s): "
            + "; ".join(live_titles[:4])
            + ". Kept a separate provisional studio-album performance identity."
        )
    return {**recording, **detail}, None


def artist_credit_matches(credits: list[dict[str, Any]], expected_artist: str) -> bool:
    expected = set(norm(expected_artist).split()) - {"and", "the"}
    observed = set()
    for item in credits or []:
        artist = item.get("artist") or {}
        # Preserve the credited alias and the linked MusicBrainz artist's
        # canonical name; e.g. the Money Jungle credit says "Charlie Mingus"
        # while the linked artist entity is "Charles Mingus".
        for name in (item.get("name"), artist.get("name")):
            if name:
                observed.update(set(norm(str(name)).split()) - {"and", "the"})
    return bool(expected and expected <= observed)


def find_recording(client: MusicBrainzClient, album: dict[str, Any], title: str, expected_release_id: str | None = None) -> dict[str, Any]:
    """Resolve a missing track MBID using only explicit title aliases and exact release membership."""
    aliases = (album.get("track_title_aliases") or {}).get(title, [])
    search_titles = list(dict.fromkeys([title, *aliases]))
    candidates_by_id: dict[str, tuple[int, dict[str, Any]]] = {}
    for search_title in search_titles:
        result = client.get("recording", {
            "query": f'recording:"{search_title}"',
            "limit": 50,
        })
        for item in result.get("recordings", []) or []:
            if norm(item.get("title")) != norm(search_title):
                continue
            if not artist_credit_matches(item.get("artist-credit") or [], album["artist"]):
                continue
            first_date = str(item.get("first-release-date") or "")
            if first_date and not first_date.startswith(str(album["release_year"])):
                continue
            releases = item.get("releases") or item.get("release-list") or []
            release_match = any(norm(r.get("title")) == norm(album["album"]) for r in releases)
            item_id = str(item.get("id") or "")
            if item_id:
                previous = candidates_by_id.get(item_id)
                candidate = (0 if release_match else 1, item)
                if previous is None or candidate[0] < previous[0]:
                    candidates_by_id[item_id] = candidate
    candidates = list(candidates_by_id.values())
    if not candidates:
        raise RuntimeError(f"No exact MusicBrainz recording candidate for {title} by {album['artist']} (including explicit aliases).")
    if expected_release_id:
        release_verified = []
        candidates.sort(key=lambda pair: pair[0])
        for rank, item in candidates[:12]:
            detail = lookup_entity(
                client, "recording", str(item["id"]),
                "releases+artist-credits+work-rels+work-level-rels+artist-rels",
            )
            releases = detail.get("releases") or detail.get("release-list") or []
            if any(str(release.get("id") or "") == expected_release_id for release in releases):
                # Return the recording-level relationships as well as the search
                # result so composer/work and session-personnel evidence is imported.
                release_verified.append((rank, {**item, **detail}))
        candidates = release_verified
        if not candidates:
            raise RuntimeError(f"No MusicBrainz recording candidate for {title} is linked to selected original release {expected_release_id}; refusing title-only match.")
    candidates.sort(key=lambda pair: pair[0])
    best_rank = candidates[0][0]
    best = [item for rank, item in candidates if rank == best_rank]
    if len(best) != 1:
        ids = [item.get("id") for item in best]
        raise RuntimeError(f"Ambiguous MusicBrainz recording match for {title}: {ids}")
    return best[0]



def original_release_metadata_score(release: dict[str, Any], original: dict[str, Any]) -> tuple[int, list[str]]:
    """Score an exact edition against explicitly documented original-issue fields."""
    if not original:
        return 0, []
    score=0
    matched=[]
    expected_date=str(original.get("release_date") or "")
    actual_date=str(release.get("date") or "")
    if expected_date:
        if actual_date==expected_date:
            score+=2; matched.append("exact release date")
        elif actual_date.startswith(str(original.get("release_year"))):
            score+=1; matched.append("release year")
    elif original.get("release_year") and actual_date.startswith(str(original["release_year"])):
        score+=1; matched.append("release year")
    expected_country=str(original.get("country") or "").casefold()
    if expected_country:
        if str(release.get("country") or "").casefold()==expected_country:
            score+=1; matched.append("country")
    label_info=release.get("label-info") or []
    expected_catalog=norm(str(original.get("catalog_number") or ""))
    actual_catalogs=[norm(str(item.get("catalog-number") or "")) for item in label_info]
    if expected_catalog:
        if expected_catalog in actual_catalogs:
            score+=4; matched.append("catalog number")
    expected_label=norm(str(original.get("label") or ""))
    actual_labels=[norm(str((item.get("label") or {}).get("name") or "")) for item in label_info]
    if expected_label and any(expected_label==label or expected_label in label for label in actual_labels):
        score+=2; matched.append("label")
    expected_format=norm(str(original.get("format") or ""))
    actual_formats=[norm(str(media.get("format") or "")) for media in release.get("media",[]) or []]
    if expected_format and any(expected_format in fmt for fmt in actual_formats):
        score+=1; matched.append("format")
    return score,matched



def non_original_reference_has_documented_original(album: dict[str, Any]) -> bool:
    original = album.get("original_release") or {}
    return bool(
        original.get("release_year")
        and original.get("catalog_number")
        and original.get("label")
        and original.get("format")
        and album.get("source_page")
    )


def original_release_external_metadata_is_documented(
    album: dict[str, Any], release: dict[str, Any],
) -> bool:
    """Use separately sourced issue metadata only when it fills omissions, never conflicts."""
    original = album.get("original_release") or {}
    evidence = album.get("original_release_evidence") or {}
    required_original = ("release_year", "country", "label", "catalog_number", "format")
    required_evidence = ("source_id", "source_name", "source_url", "source_locator")
    if not all(original.get(field) for field in required_original):
        return False
    if not all(str(evidence.get(field) or "").strip() for field in required_evidence):
        return False
    if evidence.get("source_type") not in {
        "database", "discography", "publication", "label_catalog", "official_site", "other"
    }:
        return False

    # External issue evidence may fill absent MusicBrainz fields, but cannot
    # override a conflicting value already present on the pinned release.
    actual_date = str(release.get("date") or "")
    if actual_date and not actual_date.startswith(str(original["release_year"])):
        return False
    actual_country = str(release.get("country") or "").casefold()
    if actual_country and actual_country != str(original["country"]).casefold():
        return False
    label_info = release.get("label-info") or []
    actual_catalogs = [norm(str(item.get("catalog-number") or "")) for item in label_info
                       if str(item.get("catalog-number") or "").strip()]
    expected_catalog = norm(str(original["catalog_number"]))
    if actual_catalogs and expected_catalog not in actual_catalogs:
        return False
    actual_labels = [norm(str((item.get("label") or {}).get("name") or "")) for item in label_info
                     if str((item.get("label") or {}).get("name") or "").strip()]
    expected_label = norm(str(original["label"]))
    if actual_labels and not any(expected_label == label or expected_label in label for label in actual_labels):
        return False
    actual_formats = [norm(str(media.get("format") or "")) for media in release.get("media", []) or []
                      if str(media.get("format") or "").strip()]
    expected_format = norm(str(original["format"]))
    if actual_formats and not any(expected_format in value for value in actual_formats):
        return False
    return True


def musicbrainz_unlisted_track_overrides_are_valid(
    album: dict[str, Any], missing_track_titles: list[str],
) -> bool:
    """Require independent title, slot, duration, composer, and personnel evidence for every MB gap."""
    overrides = album.get("musicbrainz_unlisted_track_overrides") or {}
    if set(overrides) != set(missing_track_titles) or not missing_track_titles:
        return False
    duration_overrides = album.get("duration_overrides") or {}
    composer_overrides = album.get("composer_overrides") or {}
    personnel_overrides = album.get("session_personnel_by_track") or {}
    for title in missing_track_titles:
        override = overrides.get(title) or {}
        try:
            expected_position = album.get("tracks", []).index(title) + 1
            track_number = int(override.get("track_number") or 0)
            duration_ms = int(override.get("duration_ms") or 0)
        except (ValueError, TypeError):
            return False
        if (
            not override.get("source_id") or not override.get("source_url")
            or not override.get("source_locator")
            or track_number != expected_position or duration_ms <= 0
            or title not in duration_overrides
            or title not in composer_overrides
            or title not in personnel_overrides
        ):
            return False
    return True


def pinned_reference_release_is_usable(
    detail: dict[str, Any], album: dict[str, Any], pinned_id: str,
    title_ok: bool, artist_ok: bool, coverage: int,
    missing_track_titles: list[str],
) -> bool:
    """A pinned reissue supplies track IDs; source-backed MB gaps remain provisional."""
    complete_coverage = coverage == len(album.get("tracks") or [])
    explicit_gap_coverage = musicbrainz_unlisted_track_overrides_are_valid(album, missing_track_titles)
    return bool(
        detail.get("id") == pinned_id
        and not album.get("musicbrainz_release_is_original", True)
        and non_original_reference_has_documented_original(album)
        and title_ok and artist_ok
        and (complete_coverage or explicit_gap_coverage)
    )



def pinned_original_release_with_verified_gap_is_usable(
    detail: dict[str, Any], album: dict[str, Any], pinned_id: str,
    title_ok: bool, artist_ok: bool, year_ok: bool,
    missing_track_titles: list[str],
) -> bool:
    """Accept an incomplete MB original-edition tracklist only with exact edition and per-gap evidence."""
    original = album.get("original_release") or {}
    if (
        detail.get("id") != pinned_id
        or not album.get("musicbrainz_release_is_original")
        or not title_ok or not artist_ok or not year_ok
        or not original.get("catalog_number") or not original.get("format")
    ):
        return False
    _, matched_fields = original_release_metadata_score(detail, original)
    required = []
    for field, label in (
        ("release_year", "release year"),
        ("country", "country"),
        ("label", "label"),
        ("catalog_number", "catalog number"),
        ("format", "format"),
    ):
        if original.get(field):
            required.append(label)
    return (
        all(field in matched_fields for field in required)
        and musicbrainz_unlisted_track_overrides_are_valid(album, missing_track_titles)
    )

def map_release_tracks_to_manifest(
    rows: list[dict[str, Any]], album: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Map release rows to canonical manifest titles using only explicit aliases."""
    expected_by_title = {norm(track): track for track in album.get("tracks") or []}
    for canonical_title, variants in (album.get("track_title_aliases") or {}).items():
        if canonical_title in (album.get("tracks") or []):
            for variant in variants:
                expected_by_title[norm(variant)] = canonical_title
    mapped: dict[str, dict[str, Any]] = {}
    for row in rows:
        canonical_title = expected_by_title.get(norm(row.get("title") or ""))
        if canonical_title:
            mapped[norm(canonical_title)] = row
    return mapped


def choose_release(client: MusicBrainzClient, album: dict[str, Any]) -> dict[str, Any]:
    title, artist = album["album"], album["artist"]
    pinned_id = album.get("musicbrainz_release_id")
    if pinned_id:
        detail = lookup_entity(client, "release", str(pinned_id),
            "recordings+media+labels+artist-credits+recording-level-rels+work-rels+work-level-rels+artist-rels")
        pinned_title_ok = release_title_matches(detail, album)
        pinned_artist_ok = artist_credit_matches(detail.get("artist-credit") or [], artist)
        pinned_date = str(detail.get("date") or "")
        expected = {norm(x) for x in album["tracks"]}
        aliases = album.get("track_title_aliases",{})
        pinned_rows = release_tracks(detail)
        pinned_titles = {norm(row["title"]) for row in pinned_rows}
        for canonical, variants in aliases.items():
            if any(norm(v) in pinned_titles for v in variants):
                pinned_titles.add(norm(canonical))
        coverage = len(expected & pinned_titles)
        missing_track_titles = [title for title in album["tracks"] if norm(title) not in pinned_titles]
        if pinned_reference_release_is_usable(
            detail, album, str(pinned_id), pinned_title_ok, pinned_artist_ok,
            coverage, missing_track_titles
        ):
            print(
                f"Validated pinned MusicBrainz release {pinned_id} for {title} as a tracklist reference only: "
                f"{coverage}/{len(expected)} original-program tracks; canonical original LP is represented "
                "separately from source-backed manifest metadata; "
                f"{len(missing_track_titles)} missing MusicBrainz track(s) will remain explicitly provisional."
            )
            return detail
        original = album.get("original_release") if album.get("musicbrainz_release_is_original") else None
        metadata_score,metadata_matches = original_release_metadata_score(detail,original or {})
        external_metadata_ok = original_release_external_metadata_is_documented(album, detail)
        metadata_ok = not original or (
            ((not original.get("catalog_number") or "catalog number" in metadata_matches)
             and (not original.get("format") or "format" in metadata_matches))
            or external_metadata_ok
        )
        edition_identity_verified = bool(
            original and (
                (original.get("catalog_number") and "catalog number" in metadata_matches
                 and original.get("format") and "format" in metadata_matches)
                or external_metadata_ok
            )
        )
        pinned_year_ok = (not pinned_date or pinned_date.startswith(str(album["release_year"])
                          ) or edition_identity_verified)
        if pinned_original_release_with_verified_gap_is_usable(
            detail, album, str(pinned_id), pinned_title_ok, pinned_artist_ok,
            pinned_year_ok, missing_track_titles
        ):
            print(
                f"Validated pinned original MusicBrainz edition {pinned_id} for {title}: "
                f"{coverage}/{len(expected)} MusicBrainz track rows; independently evidenced gaps "
                f"remain provisional: {missing_track_titles}."
            )
            return detail
        if detail.get("id") == pinned_id and pinned_title_ok and pinned_artist_ok and pinned_year_ok and coverage == len(expected) and metadata_ok:
            print(f"Validated pinned MusicBrainz release {pinned_id} for {title}: {coverage}/{len(expected)} original-program tracks.")
            return detail
        if (detail.get("id") == pinned_id and pinned_title_ok and pinned_artist_ok and pinned_year_ok
                and album.get("original_release") and not album.get("musicbrainz_release_is_original") and coverage > 0):
            print(f"Retaining pinned MusicBrainz release {pinned_id} for {title} as a partial-format reference only: {coverage}/{len(expected)} original-program tracks; canonical original LP will be represented separately from explicit manifest metadata.")
            return detail
        print(f"Rejecting pinned MusicBrainz release {pinned_id} for {title}: title={pinned_title_ok}, artist={pinned_artist_ok}, year={pinned_year_ok}, track coverage={coverage}/{len(expected)}, missing original-program titles={missing_track_titles}, original-edition metadata={metadata_matches}; searching for a complete original-program release instead.")
    # Resolve the album-level composition of editions first. MusicBrainz
    # recommends search -> MBID -> lookup/browse; browsing a release-group
    # avoids relying on a title-only release search and gives us the complete
    # edition set (including results beyond the 25-item lookup include limit).
    candidates = []
    group_result = client.get("release-group", {
        "query": f'releasegroup:"{title}" AND artist:"{artist}"',
        "limit": 25,
    })
    groups = group_result.get("release-groups") or group_result.get("release_groups") or []
    exact_groups = [
        group for group in groups
        if norm(group.get("title")) == norm(title)
        and artist_credit_matches(group.get("artist-credit") or [], artist)
    ]
    for group in exact_groups:
        offset = 0
        total = None
        while offset < 500:
            page = client.get("release", {
                "release-group": str(group["id"]),
                "limit": 100,
                "offset": offset,
                "inc": "artist-credits",
            })
            releases = page.get("releases") or []
            if not releases:
                break
            for hit in releases:
                if not release_title_matches(hit, album):
                    continue
                if not artist_credit_matches(hit.get("artist-credit") or [], artist):
                    continue
                hit_year = str(hit.get("date") or "")[:4]
                if hit_year and hit_year != str(album["release_year"]):
                    continue
                candidates.append(hit)
            total = page.get("release-count", total)
            offset += len(releases)
            if len(releases) < 100 or (total is not None and offset >= int(total)):
                break
    # Fall back to the release search index if the release-group browse has
    # no usable exact-title edition. This is still followed by exact lookup.
    if not candidates:
        result = client.get("release", {
            "query": f'release:"{title}" AND artist:"{artist}"',
            "limit": 100,
        })
        candidates = []
        for hit in result.get("releases", []) or []:
            if not release_title_matches(hit, album):
                continue
            if not artist_credit_matches(hit.get("artist-credit") or [], artist):
                continue
            date = str(hit.get("date") or "")
            year = date[:4] if re.match(r"^\d{4}", date) else None
            if year and year != str(album["release_year"]):
                continue
            candidates.append(hit)
    if not candidates:
        raise RuntimeError(f"No exact MusicBrainz release match for {title} by {artist} ({album['release_year']}).")
    # Evaluate actual release media before selecting an edition. A title/year
    # search can return an incomplete or trackless release; the best match is
    # the release whose own tracklist contains the approved original program.
    candidates.sort(key=lambda x: (
        0 if str(x.get("date") or "").startswith(str(album["release_year"])) else 1,
        0 if str(x.get("country") or "").upper() == "US" else 1,
        -(int(x.get("track-count") or 0)),
        str(x.get("id") or ""),
    ))
    expected = {norm(track) for track in album["tracks"]}
    evaluated = []
    for hit in candidates[:40]:
        detail = lookup_entity(client, "release", str(hit["id"]), "recordings+media+labels+artist-credits+recording-level-rels+work-rels+work-level-rels+artist-rels")
        if detail.get("id") != hit.get("id"):
            continue
        rows = release_tracks(detail)
        matched_rows = map_release_tracks_to_manifest(rows, album)
        mapping = {key: str((row.get("recording") or {}).get("id") or "")
                   for key, row in matched_rows.items()}
        coverage = len(set(mapping) & expected)
        missing_titles = [track for track in album["tracks"] if norm(track) not in mapping]
        metadata_score,metadata_matches=original_release_metadata_score(
            detail,album.get("original_release") if album.get("musicbrainz_release_is_original") else {})
        evaluated.append((coverage,metadata_score,metadata_matches,mapping,hit,detail))
        print(f"MusicBrainz release candidate {hit.get('id')} {hit.get('date')} {hit.get('country')} "
              f"catalogs={[x.get('catalog-number') for x in detail.get('label-info',[]) or []]} "
              f"formats={[x.get('format') for x in detail.get('media',[]) or []]} "
              f"coverage={coverage}/{len(expected)} missing-original-program-titles={missing_titles} "
              f"original-metadata={metadata_matches}")
    if not evaluated:
        raise RuntimeError(f"No readable MusicBrainz release tracklist for {title}.")
    best_coverage = max(item[0] for item in evaluated)
    best = [item for item in evaluated if item[0] == best_coverage]
    if best_coverage < len(expected):
        best_missing = [track for track in album["tracks"] if norm(track) not in best[0][3]]
        raise RuntimeError(f"No MusicBrainz release candidate contains the complete expected original-program tracklist for {title}: best coverage {best_coverage}/{len(expected)}, missing titles={best_missing}. Refusing a partial or potentially wrong release.")
    if album.get("musicbrainz_release_is_original") and album.get("original_release"):
        best_metadata_score=max(item[1] for item in best)
        best=[item for item in best if item[1]==best_metadata_score]
        if album["original_release"].get("catalog_number") and not any("catalog number" in item[2] for item in best):
            raise RuntimeError(f"No complete MusicBrainz release for {title} matched the documented original catalog number {album['original_release']['catalog_number']}.")
    # Multiple editions are safe only when their matched title->recording-ID
    # map is identical. Otherwise the release identity is genuinely ambiguous.
    maps = {tuple(sorted(item[3].items())) for item in best}
    if len(maps) > 1:
        raise RuntimeError(f"Ambiguous original-release tracklists for {title}; top metadata-matched candidates map titles to different recording IDs.")
    best.sort(key=lambda item: (
        0 if str(item[4].get("date") or "").startswith(str(album["release_year"])) else 1,
        0 if str(item[4].get("country") or "").upper() == "US" else 1,
        str(item[4].get("date") or "9999"),
        str(item[4].get("id") or ""),
    ))
    selected_detail = best[0][5]
    print(f"Selected MusicBrainz release {selected_detail['id']} for {title}: {best_coverage}/{len(expected)} expected tracks present.")
    return selected_detail


def release_tracks(release: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for medium in release.get("media", []) or []:
        for index, track in enumerate(medium.get("tracks", []) or [], 1):
            recording = track.get("recording") or {}
            rows.append({
                "title": str(track.get("title") or recording.get("title") or "").strip(),
                "recording": recording,
                "track": track,
                "disc": int(medium.get("position") or 1),
                "number": int(track.get("position") or index),
            })
    return rows


def release_track_duration_ms(row: dict[str, Any] | None) -> int | None:
    """Prefer the exact release-track length; fall back to recording length."""
    if not row:
        return None
    track = row.get("track") or {}
    recording = row.get("recording") or {}
    for value in (track.get("length"), recording.get("length")):
        try:
            duration = int(value) if value is not None else 0
        except (TypeError, ValueError):
            continue
        if duration > 0:
            return duration
    return None



def promote_release_track_duration(db: sqlite3.Connection, recording_id: str,
                                   release_id: str) -> int | None:
    """Fill a recording duration from its exact release track when available."""
    db.execute("""UPDATE recording SET duration_ms=COALESCE(
        duration_ms,
        (SELECT duration_ms FROM release_track
         WHERE recording_id=? AND release_id=? AND duration_ms IS NOT NULL
         LIMIT 1))
        WHERE id=?""", (recording_id, release_id, recording_id))
    row = db.execute("SELECT duration_ms FROM recording WHERE id=?", (recording_id,)).fetchone()
    return row[0] if row else None


def ensure_recording(db: sqlite3.Connection, recording: dict[str, Any]) -> str:
    mbid = str(recording["id"])
    rid = stable_id("recording", mbid)
    title = str(recording.get("title") or "Untitled recording").strip()
    duration = recording.get("length")
    try:
        duration = int(duration) if duration and int(duration) > 0 else None
    except (TypeError, ValueError):
        duration = None
    # This function is called only after the recording MBID is established
    # by the pinned MusicBrainz release track or an exact pinned-release match.
    # Verify the identity here; required metadata completeness is still checked
    # separately before the album batch can be published.
    db.execute(
        """INSERT INTO recording(id,canonical_title,duration_ms,review_status)
           VALUES(?,?,?,'verified')
           ON CONFLICT(id) DO UPDATE SET
             duration_ms=COALESCE(recording.duration_ms,excluded.duration_ms),
             review_status=CASE WHEN recording.review_status='candidate'
                                THEN 'verified' ELSE recording.review_status END""",
        (rid, title, duration),
    )
    db.execute(
        """INSERT OR IGNORE INTO external_identifier
           (id,entity_type,entity_id,namespace,external_id,source_id)
           VALUES(?,?,?,?,?,?)""",
        (stable_id("recording-xid", mbid), "recording", rid,
         "musicbrainz-recording", mbid, SOURCE_ID),
    )
    return rid

def ensure_provisional_recording(db: sqlite3.Connection, album: dict[str, Any],
                                 release: dict[str, Any], title: str, position: int,
                                 identity_release_id: str | None = None,
                                 source_override: dict[str, Any] | None = None) -> str:
    """Create a local, non-mergeable identity anchored to a source-backed original track slot."""
    release_mbid = str(release["id"])
    identity_key = identity_release_id or release_mbid
    rid = stable_id("provisional-recording", f"{identity_key}:1:{position}:{norm(title)}")
    source_override = source_override or {}
    source_id = str(source_override.get("source_id") or "wikipedia")
    source_url = str(source_override.get("source_url") or album["source_page"])
    source_locator = str(source_override.get("source_locator") or f"Original album tracklist, position {position}")
    source_name = str(source_override.get("source_name") or source_id.replace("-", " ").title())
    source_type = str(source_override.get("source_type") or "publication")
    if source_type not in {"database", "discography", "publication", "label_catalog", "official_site", "other"}:
        source_type = "other"
    db.execute(
        """INSERT OR IGNORE INTO source
           (id,name,source_type,url,attribution_text,notes)
           VALUES(?,?,?,?,?,?)""",
        (source_id, source_name, source_type, source_url,
         str(source_override.get("attribution_text") or source_name),
         str(source_override.get("source_notes") or "Source for the original album track slot; recording-level MusicBrainz identity remains unresolved.")),
    )
    db.execute(
        """INSERT OR IGNORE INTO recording(id,canonical_title,duration_ms,review_status,notes)
           VALUES(?,?,NULL,'needs_review',?)""",
        (rid, title,
         "Provisional original-album performance identity; MusicBrainz recording ID unresolved. Do not merge on title or duration."),
    )
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
           (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
            source_locator,confidence,assertion_status,notes)
           VALUES(?,?,?,?,?,?,?,?, 'medium','candidate',?)""",
        (stable_id("provisional-recording-basis", rid), "recording", rid, "identity_basis",
         json.dumps({"releaseMusicBrainzId": release_mbid, "originalReleaseId": identity_release_id,
                     "disc": 1, "trackNumber": position, "title": title}, ensure_ascii=False),
         source_id, source_url, source_locator,
         "Performance is distinguished by its source-backed original release track slot; no external recording identity was established."),
    )
    return rid


def import_original_release_track(
    db: sqlite3.Connection, album: dict[str, Any], original_release_id: str,
    recording_id: str, title: str, position: int, duration_ms: int | None,
    track_source: dict[str, Any] | None = None,
) -> None:
    """Build the canonical original LP tracklist independently of a reissue/reference tracklist."""
    original = album.get("original_release") or {}
    track_source = track_source or album.get("tracklist_source") or {}
    source_id = str(track_source.get("source_id") or original.get("source_id") or "wikipedia")
    source_url = str(track_source.get("source_url") or original.get("source_url") or album["source_page"])
    source_locator = str(track_source.get("source_locator") or original.get("source_locator") or f"Original LP track {position}")
    source_name = str(track_source.get("source_name") or original.get("source_name") or source_id.replace("-", " ").title())
    source_type = str(track_source.get("source_type") or original.get("source_type") or "publication")
    if source_type not in {"database", "discography", "publication", "label_catalog", "official_site", "other"}:
        source_type = "other"
    source_notes = str(track_source.get("source_notes") or original.get("notes") or source_name)
    db.execute(
        """INSERT OR IGNORE INTO source
           (id,name,source_type,url,attribution_text,notes)
           VALUES(?,?,?,?,?,?)""",
        (source_id, source_name, source_type, source_url,
         str(track_source.get("attribution_text") or original.get("attribution_text") or source_name),
         source_notes),
    )
    existing = db.execute(
        """SELECT id,recording_id,track_title FROM release_track
           WHERE release_id=? AND disc_number=1 AND track_number=?""",
        (original_release_id, position),
    ).fetchone()
    if existing:
        if norm(str(existing["track_title"])) != norm(title):
            raise RuntimeError(
                f"{album['album']}: source-backed original track {position} conflicts with existing "
                f"release-track title {existing['track_title']!r}; refusing to overwrite."
            )
        if existing["recording_id"] not in (None, recording_id):
            raise RuntimeError(
                f"{album['album']}: original track {position} already points to a different recording identity."
            )
        db.execute(
            "UPDATE release_track SET recording_id=?,duration_ms=COALESCE(duration_ms,?) WHERE id=?",
            (recording_id, duration_ms, existing["id"]),
        )
    else:
        db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,track_title,duration_ms)
               VALUES(?,?,?,1,?,?,?)""",
            (stable_id("original-release-track", f"{original_release_id}:1:{position}"),
             original_release_id, recording_id, position, title, duration_ms),
        )
    status = str(track_source.get("status") or original.get("status") or "candidate")
    assertion_status = "accepted" if status == "verified" else status
    confidence = str(track_source.get("confidence") or original.get("confidence") or "medium")
    db.execute(
        """INSERT OR IGNORE INTO source_assertion
           (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
            source_locator,confidence,assertion_status,notes)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (stable_id("original-release-tracklist-entry", f"{original_release_id}:{position}:{title}"),
         "release", original_release_id, "tracklist_entry",
         json.dumps({"title": title, "position": position, "recordingId": recording_id}, ensure_ascii=False),
         source_id, source_url, source_locator, confidence, assertion_status,
         "Original LP track order is represented separately from the MusicBrainz reference edition."),
    )


def import_manifest_session_personnel(db: sqlite3.Connection, recording_id: str,
                                        album: dict[str, Any], expected_title: str) -> int:
    """Import track-applicable personnel from a cited album/session source."""
    track_source = (album.get("session_personnel_by_track") or {}).get(expected_title) or {}
    roster = track_source.get("personnel") or album.get("session_personnel") or []
    if not roster:
        return 0
    source_id = str(track_source.get("source_id") or album.get("session_personnel_source_id") or "")
    source_url = str(track_source.get("source_url") or album.get("session_personnel_source_url") or "")
    source_name = track_source.get("source_name") or album.get("session_personnel_source_name") or source_id
    source_attribution = track_source.get("attribution") or album.get("session_personnel_attribution") or "Source attribution retained in recording-level assertions."
    source_type = str(track_source.get("source_type") or album.get("session_personnel_source_type") or "official_site")
    if source_type not in {"database", "discography", "publication", "label_catalog", "official_site", "other"}:
        source_type = "other"
    session_description = track_source.get("session_description") or album.get("session_description")
    if not source_id or not source_url:
        raise RuntimeError(f"{album['album']} / {expected_title}: session personnel require a named source and URL.")
    db.execute("""INSERT OR IGNORE INTO source
        (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
        VALUES(?,?,?,?,NULL,NULL,?,?)""",
        (source_id, source_name, source_type, source_url, source_attribution,
         "Track/session-specific personnel source for the approved album pilot."))
    imported = 0
    for order, entry in enumerate(roster, start=1):
        name = str(entry.get("name") or "").strip()
        instrument = str(entry.get("instrument") or "").strip()
        if not name or not instrument:
            continue
        person = db.execute("SELECT id FROM person WHERE lower(canonical_name)=lower(?) ORDER BY id LIMIT 1",
                            (name,)).fetchone()
        person_id = person["id"] if person else stable_id("person-name", norm(name))
        db.execute("INSERT OR IGNORE INTO person(id,canonical_name) VALUES(?,?)", (person_id, name))
        credit_id = stable_id("recording-credit", f"{recording_id}:{person_id}:performer")
        role_note = instrument
        db.execute("""INSERT OR IGNORE INTO recording_credit
            (id,recording_id,person_id,credit_type,credited_as,role_note,source_status,display_order)
            VALUES(?,?,?,'performer',?,?, 'verified',?)""",
            (credit_id, recording_id, person_id, name, role_note, order))
        instrument_id = stable_id("instrument", norm(instrument))
        db.execute("INSERT OR IGNORE INTO instrument(id,name,family) VALUES(?,?,NULL)",
                   (instrument_id, instrument))
        db.execute("INSERT OR IGNORE INTO recording_credit_instrument(credit_id,instrument_id) VALUES(?,?)",
                   (credit_id, instrument_id))
        assertion = {"person": name, "person_id": person_id, "role": instrument,
                     "track": expected_title, "session": session_description}
        db.execute("""INSERT OR IGNORE INTO source_assertion
            (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
             source_locator,confidence,assertion_status,notes)
            VALUES(?,?,?,?,?,?,?,?, 'high','accepted',?)""",
            (stable_id("session-personnel-assertion", f"{recording_id}:{person_id}:{source_id}"),
             "recording", recording_id, "performer_credit",
             json.dumps(assertion, ensure_ascii=False), source_id, source_url,
             f"{album['album']} — {expected_title}; {session_description or 'session personnel'}",
             "Explicit session/album personnel roster applies to this original-program track; source and locator are retained."))
        imported += 1
    return imported


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="data/pilot-albums.json")
    parser.add_argument("--db", default="data/pilot.sqlite3")
    parser.add_argument("--pause", type=float, default=1.1)
    parser.add_argument("--max-retries", type=int, default=8)
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    expected = int(manifest["expected_track_count"])
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    client = MusicBrainzClient(pause=args.pause, max_retries=args.max_retries)
    total = 0
    with sqlite3.connect(db_path) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        db.execute("INSERT OR IGNORE INTO source(id,name,source_type,url,license_name,terms_url,attribution_text,notes) VALUES(?,?,?,?,?,?,?,?)",
                   (SOURCE_ID, "MusicBrainz Core", "database", "https://musicbrainz.org/", "CC0 1.0",
                    "https://musicbrainz.org/doc/About/Data_License", "MusicBrainz Core data; CC0 1.0.",
                    "Targeted album-release lookup for the four-album pilot."))
        db.execute("INSERT OR IGNORE INTO source(id,name,source_type,url,license_name,terms_url,attribution_text,notes) VALUES(?,?,?,?,?,?,?,?)",
                   ("wikipedia", "Wikipedia album articles", "publication", "https://en.wikipedia.org/",
                    "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/",
                    "Wikipedia contributors; article and revision identifiers retained; CC BY-SA 4.0.",
                    "Original album tracklist evidence for the four-album pilot."))
        db.execute("INSERT OR IGNORE INTO source(id,name,source_type,url,license_name,terms_url,attribution_text,notes) VALUES(?,?,?,?,?,?,?,?)",
                   ("musicbrainz-core", "MusicBrainz Web Service v2", "database", "https://musicbrainz.org/",
                    "CC0", "https://creativecommons.org/publicdomain/zero/1.0/",
                    "MusicBrainz contributors; data released under CC0.",
                    "Release, recording, work, artist-credit and relationship metadata from MusicBrainz Web Service v2."))
        db.execute("INSERT OR IGNORE INTO source(id,name,source_type,url,license_name,terms_url,attribution_text,notes) VALUES(?,?,?,?,?,?,?,?)",
                   ("milesdavis_official", "Miles Davis Official Site", "official_site", "https://milesdavis.com/",
                    None, None, "Miles Davis official website; label/estate editorial content.",
                    "Original issue details, original-program tracklist, and session/date key."))
        for album in manifest["albums"]:
            original_source=album.get("original_release") or {}
            original_source_id=original_source.get("source_id")
            if original_source_id:
                original_source_name=original_source.get("source_name") or original_source_id.replace("-"," ").title()
                original_source_type=original_source.get("source_type") or "publication"
                original_source_url=original_source.get("source_url") or album.get("source_page") or "https://example.invalid/"
                original_source_attribution=original_source.get("attribution_text") or original_source_name
                original_source_notes=original_source.get("notes") or "Original release metadata source supplied by the pilot manifest."
                db.execute("""INSERT OR IGNORE INTO source
                    (id,name,source_type,url,license_name,terms_url,attribution_text,notes)
                    VALUES(?,?,?,?,NULL,NULL,?,?)""",
                    (original_source_id,original_source_name,original_source_type,original_source_url,
                     original_source_attribution,original_source_notes))
            release = choose_release(client, album)
            tracks = release_tracks(release)
            # Use the same explicit title-alias mapping used by release selection.
            # Without this, a pinned release could pass coverage via an alias but
            # the import loop would drop that track before metadata validation.
            matched = map_release_tracks_to_manifest(tracks, album)
            release_is_original = album.get("musicbrainz_release_is_original", True)
            actual_release_date = str(release.get("date") or "").strip() or None
            if release_is_original and actual_release_date:
                release_year = actual_release_date[:4]
                if release_year != str(album["release_year"]):
                    original_meta=album.get("original_release") or {}
                    _,meta_matches=original_release_metadata_score(release,original_meta)
                    exact_edition=bool(original_meta.get("catalog_number") and "catalog number" in meta_matches
                                       and original_meta.get("format") and "format" in meta_matches)
                    if not exact_edition:
                        raise RuntimeError(f"{album['album']}: selected original release year {release_year} conflicts with approved original year and no exact catalog/format evidence resolves the edition.")
                    print(f"Preserving release-year conflict for {album['album']}: MusicBrainz={release_year}, archival catalogue={original_meta.get('release_date') or original_meta.get('release_year')}; exact catalog/format identify the original issue.")
            import_release_appearance(db, release)
            reference_release_id = stable_id("release", str(release["id"]))
            original_release_id = None
            if album.get("original_release"):
                original = album["original_release"]
                original_release_id = (reference_release_id if release_is_original else stable_id(
                    "pilot-original-release",
                    f"{album['album']}:{original['release_year']}:{original.get('catalog_number') or ''}",
                ))
                original_date=str(original.get("release_date") or original["release_year"])
                original_precision="day" if len(original_date)==10 else "month" if len(original_date)==7 else "year"
                original_source_id=original.get("source_id","wikipedia")
                original_source_url=original.get("source_url") or album["source_page"]
                original_source_locator=original.get("source_locator","Original LP issue metadata")
                original_confidence=original.get("confidence","medium")
                original_status=original.get("status","candidate")
                original_assertion_status="accepted" if original_status=="verified" else original_status
                original_notes=original.get("notes") or "Original LP issue metadata; verify against primary issue documentation."
                db.execute(
                    """INSERT OR IGNORE INTO release
                       (id,title,release_date,release_date_precision,country,label,catalog_number,format,
                        musicbrainz_release_id,notes)
                       VALUES(?,?,?,?,?,?,?,?,NULL,?)""",
                    (original_release_id, original.get("title") or album["album"],
                     original_date,original_precision,original.get("country"),original.get("label"),
                     original.get("catalog_number"),original.get("format"),original_notes),
                )
                if original_release_id == reference_release_id:
                    mb_release_entity_title=str(release.get("title") or "")
                    canonical_release_title=original.get("title") or album["album"]
                    if mb_release_entity_title and norm(mb_release_entity_title)!=norm(canonical_release_title):
                        db.execute("UPDATE release SET title=? WHERE id=?",
                                   (canonical_release_title,original_release_id))
                        db.execute("""INSERT OR IGNORE INTO source_assertion
                            (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                             source_locator,confidence,assertion_status,notes)
                            VALUES(?,?,?,'musicbrainz_release_entity_title',?,?,?,?, 'high','accepted',?)""",
                            (stable_id("musicbrainz-release-entity-title",original_release_id),
                             "release",original_release_id,mb_release_entity_title,SOURCE_ID,
                             f"https://musicbrainz.org/release/{release.get('id')}",
                             "MusicBrainz release entity title",
                             "The canonical album/release display title is normalized to the original album title; the MusicBrainz release entity title is retained here as provenance."))
                db.execute("""UPDATE release SET
                    release_date=CASE WHEN substr(COALESCE(release_date,''),1,4)=? AND release_date_precision='year' AND ?='day'
                        THEN ? ELSE COALESCE(release_date,?) END,
                    release_date_precision=CASE WHEN substr(COALESCE(release_date,''),1,4)=? AND release_date_precision='year' AND ?='day'
                        THEN 'day' ELSE COALESCE(release_date_precision,?) END,
                    country=COALESCE(country,?),label=COALESCE(label,?),
                    catalog_number=COALESCE(catalog_number,?),format=COALESCE(format,?)
                    WHERE id=?""",
                    (str(original["release_year"]),original_precision,original_date,original_date,
                     str(original["release_year"]),original_precision,original_precision,
                     original.get("country"),original.get("label"),original.get("catalog_number"),
                     original.get("format"),original_release_id))
                ref_credits=db.execute(
                    """SELECT artist_mbid,credited_name,artist_type,person_id,group_id,source_status,display_order
                       FROM release_artist_credit WHERE release_id=?""",(reference_release_id,)
                ).fetchall()
                for credit in ref_credits:
                    db.execute("""INSERT OR IGNORE INTO release_artist_credit
                        (id,release_id,artist_mbid,credited_name,artist_type,person_id,group_id,source_status,display_order)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                        (stable_id("original-release-artist-credit",
                                   f"{original_release_id}:{credit['artist_mbid']}:{credit['display_order']}"),
                         original_release_id,credit["artist_mbid"],credit["credited_name"],credit["artist_type"],
                         credit["person_id"],credit["group_id"],credit["source_status"],credit["display_order"]))
                original_fields=[("original_release_year",str(original["release_year"])),
                                 ("release_date",original_date if original_date!=str(original["release_year"]) else None),
                                 ("label",original.get("label")),("catalog_number",original.get("catalog_number"))]
                for field_name,value in original_fields:
                    if not value: continue
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                         source_locator,confidence,assertion_status,notes)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (stable_id("original-release-field",f"{original_release_id}:{field_name}"),
                         "release",original_release_id,field_name,value,original_source_id,original_source_url,
                         original_source_locator,original_confidence,original_assertion_status,original_notes))
            release_id = reference_release_id
            if actual_release_date:
                db.execute(
                    """UPDATE release SET
                         release_date=COALESCE(release_date,?),
                         release_date_precision=CASE WHEN release_date IS NULL THEN ? ELSE release_date_precision END
                       WHERE id=?""",
                    (actual_release_date, "day" if len(actual_release_date)==10 else "month" if len(actual_release_date)==7 else "year", release_id),
                )
            if release_is_original:
                db.execute(
                    """INSERT OR IGNORE INTO source_assertion
                       (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                        source_locator,confidence,assertion_status,notes)
                       VALUES(?,?,?,?,?,'wikipedia',?,?, 'medium','candidate',?)""",
                    (stable_id("pilot-original-release-year", str(release["id"])),
                     "release", release_id, "original_release_year", str(album["release_year"]),
                     album["source_page"], "Original album publication year",
                     "Original-release year from the approved pilot manifest; not copied to a later reissue."),
                )
            for expected_index, expected_title in enumerate(album["tracks"], start=1):
                row = matched.get(norm(expected_title))
                if row is None:
                    aliases = album.get("track_title_aliases", {}).get(expected_title, [])
                    row = next((matched.get(norm(alias)) for alias in aliases if matched.get(norm(alias))), None)
                unlisted_override = (album.get("musicbrainz_unlisted_track_overrides") or {}).get(expected_title) or {}
                synthetic_track = row is None and not original_release_id
                # Keep the release-track's embedded recording payload separately from
                # its identity decision. A recording may have no usable MBID (or may
                # fail studio-identity validation) while still carrying MusicBrainz
                # work/composer relationships and an exact track duration.
                track_recording = (row or {}).get("recording") or {}
                recording = track_recording if track_recording.get("id") else None
                match_note = None
                if recording is None and release_is_original:
                    try:
                        # Search MusicBrainz only for this missing track identity.
                        # find_recording requires an exact title or explicit manifest
                        # alias, credited artist, release year, and membership in this
                        # pinned original release; it refuses ambiguous or title-only matches.
                        recording = find_recording(client, album, expected_title, str(release.get("id") or ""))
                    except RuntimeError as exc:
                        match_note = str(exc)
                if recording is None and not match_note:
                    if not release_is_original:
                        match_note = ("MusicBrainz release is an expanded reissue used only as a tracklist reference; "
                                      "no external recording ID was established for the original LP performance.")
                    else:
                        match_note = ("No MusicBrainz recording ID was found that is linked to the exact pinned original release; "
                                      "kept the track unpublished pending a verified identity.")
                provisional = recording is None
                if provisional:
                    rid = ensure_provisional_recording(
                        db, album, release, expected_title, expected_index,
                        original_release_id, unlisted_override
                    )
                else:
                    if not recording.get("id"):
                        raise RuntimeError(f"{album['album']} / {expected_title}: MusicBrainz recording has no ID.")
                    rid = ensure_recording(db, recording)
                db.execute("UPDATE recording SET canonical_title=? WHERE id=?", (expected_title, rid))
                if original_release_id:
                    original_track_duration=release_track_duration_ms(row)
                    # Keep the canonical recording duration populated from the exact
                    # selected release track when MusicBrainz omits recording.length.
                    if original_track_duration:
                        db.execute("""UPDATE recording SET duration_ms=COALESCE(duration_ms,?)
                            WHERE id=?""", (original_track_duration,rid))
                    if original_release_id == reference_release_id:
                        updated=db.execute("""UPDATE release_track
                            SET recording_id=?,track_title=?,duration_ms=COALESCE(duration_ms,?)
                            WHERE release_id=? AND disc_number=1 AND track_number=?""",
                            (rid,expected_title,original_track_duration,original_release_id,expected_index))
                        if updated.rowcount==0:
                            db.execute("""INSERT OR IGNORE INTO release_track
                                (id,release_id,recording_id,disc_number,track_number,track_title,duration_ms)
                                VALUES(?,?,?,1,?,?,?)""",
                                (stable_id("original-release-track",f"{original_release_id}:1:{expected_index}"),
                                 original_release_id,rid,expected_index,expected_title,original_track_duration))
                    else:
                        db.execute("""INSERT OR IGNORE INTO release_track
                            (id,release_id,recording_id,disc_number,track_number,track_title,duration_ms)
                            VALUES(?,?,?,1,?,?,?)""",
                            (stable_id("original-release-track",f"{original_release_id}:1:{expected_index}"),
                             original_release_id,rid,expected_index,expected_title,original_track_duration))
                    # Some MusicBrainz release imports already have the exact
                    # release-track length even when the pinned lookup row does
                    # not. Promote that same-release value onto the canonical
                    # recording so the catalogue export does not lose it.
                    # original_release_id is already a local release ID
                    # when the selected MusicBrainz edition is the original.
                    promote_release_track_duration(db, rid, original_release_id)
                    original_year=str(original["release_year"])
                    db.execute("""UPDATE recording SET
                        earliest_release_date=CASE WHEN earliest_release_date IS NULL OR substr(earliest_release_date,1,4)>?
                            OR (substr(earliest_release_date,1,4)=? AND earliest_release_precision='year' AND ?='day')
                            THEN ? ELSE earliest_release_date END,
                        earliest_release_precision=CASE WHEN earliest_release_date IS NULL OR substr(earliest_release_date,1,4)>?
                            OR (substr(earliest_release_date,1,4)=? AND earliest_release_precision='year' AND ?='day')
                            THEN ? ELSE earliest_release_precision END
                        WHERE id=?""",
                        (original_year,original_year,original_precision,original_date,
                         original_year,original_year,original_precision,original_precision,rid))
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                         source_locator,confidence,assertion_status,notes)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (stable_id("original-earliest-release",f"{rid}:{original_date}"),
                         "recording",rid,"earliest_release_date",original_date,original_source_id,original_source_url,
                         original_source_locator,original_confidence,original_assertion_status,original_notes))
                    db.execute("""INSERT OR IGNORE INTO source_assertion
                        (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                         source_locator,confidence,assertion_status,notes)
                        VALUES(?,?,?,?,?,'wikipedia',?,?, 'medium','candidate',?)""",
                        (stable_id("original-release-tracklist-entry",f"{original_release_id}:{expected_index}"),
                         "release",original_release_id,"tracklist_entry",
                         json.dumps({"title":expected_title,"position":expected_index,"recordingId":rid},ensure_ascii=False),
                         album["source_page"],f"Original LP track {expected_index}",
                         "Tracklist entry for the original LP; recording identity is provisional unless separately verified."))
                if row is not None and not provisional:
                    release_id_for_track = stable_id("release", str(release["id"]))
                    db.execute("""UPDATE release_track SET recording_id=?,track_title=?
                        WHERE release_id=? AND disc_number=? AND track_number=? AND recording_id IS NULL""",
                        (rid,expected_title,release_id_for_track,row["disc"],row["number"]))
                # Promote the exact selected MusicBrainz release-track duration
                # even when the manifest has no separate original_release object.
                # The release-track row is the authoritative duration fallback for
                # this exact release/disc/track; do not require a recording.length.
                if row is not None:
                    release_id_for_track = stable_id("release", str(release["id"]))
                    track_duration = release_track_duration_ms(row)
                    db.execute("""UPDATE release_track SET recording_id=?,track_title=?,
                        duration_ms=COALESCE(duration_ms,?)
                        WHERE release_id=? AND disc_number=? AND track_number=?""",
                        (rid,expected_title,track_duration,release_id_for_track,row["disc"],row["number"]))
                    promote_release_track_duration(db, rid, release_id_for_track)
                artist_credits = (recording or {}).get("artist-credit") or []
                if artist_credits:
                    import_recording_artist_credits(db, rid, [
                        {"id": str((x.get("artist") or {}).get("id") or ""),
                         "name": str(x.get("name") or (x.get("artist") or {}).get("name") or ""),
                         "entityType": str((x.get("artist") or {}).get("type") or "unknown").casefold()
                         if str((x.get("artist") or {}).get("type") or "").casefold() in {"person","group"}
                         else "unknown"}
                        for x in artist_credits
                        if (x.get("artist") or {}).get("id") and (x.get("name") or (x.get("artist") or {}).get("name"))
                    ])
                # The album release lookup requested recording-level-rels,
                # work-rels and work-level-rels. Those relationships are embedded
                # under each track's recording object, so import them directly.
                # This avoids another 25 serial lookups and keeps all track metadata
                # from one consistent MusicBrainz snapshot.
                full_recording = track_recording if track_recording.get("relations") else (recording or track_recording)
                import_manifest_session_personnel(db, rid, album, expected_title)
                if full_recording.get("relations"):
                    import_recording_session_relationships(db, rid, full_recording)
                    import_recording_personnel_relationships(db, rid, full_recording)
                    import_work_relationships(db, rid, full_recording)
                duration_override = album.get("duration_overrides", {}).get(expected_title)
                if duration_override:
                    import_manifest_duration_override(db, rid, album, expected_title, duration_override)
                composer_override = album.get("composer_overrides", {}).get(expected_title)
                if composer_override:
                    import_manifest_composer_override(db, rid, album, expected_title, composer_override)
                if full_recording.get("artist-credit"):
                    import_recording_artist_credits(db, rid, [
                        {"id": str((x.get("artist") or {}).get("id") or ""),
                         "name": str(x.get("name") or (x.get("artist") or {}).get("name") or ""),
                         "entityType": str((x.get("artist") or {}).get("type") or "unknown").casefold()
                         if str((x.get("artist") or {}).get("type") or "").casefold() in {"person","group"}
                         else "unknown"}
                        for x in full_recording["artist-credit"]
                        if (x.get("artist") or {}).get("id") and (x.get("name") or (x.get("artist") or {}).get("name"))
                    ])
                title_source_id = (
                    str(unlisted_override.get("source_id")) if unlisted_override
                    else "wikipedia" if provisional else SOURCE_ID
                )
                title_source_url = (
                    str(unlisted_override.get("source_url")) if unlisted_override
                    else album["source_page"] if provisional
                    else f"https://musicbrainz.org/recording/{recording['id']}"
                )
                title_source_locator = (
                    str(unlisted_override.get("source_locator")) if unlisted_override
                    else f"{album['album']} track {row['number'] if row else expected_index}"
                )
                title_confidence = str(unlisted_override.get("confidence") or ("high" if unlisted_override else "medium"))
                title_status = str(unlisted_override.get("status") or ("accepted" if unlisted_override else "candidate"))
                title_notes = (
                    str(unlisted_override.get("notes") or
                        "Original LP track title and position are independently sourced; no MusicBrainz recording row exists, so the local recording identity remains provisional.")
                    if unlisted_override else
                    ("Provisional local performance identity; " + (match_note or "external recording identity not established."))
                    if provisional else
                    "Canonical title normalized to the approved original-album track name; recording identity remains the MusicBrainz recording ID."
                )
                db.execute(
                    """INSERT OR IGNORE INTO source_assertion
                       (id,entity_type,entity_id,field_name,asserted_value,source_id,source_url,
                        source_locator,confidence,assertion_status,notes)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (stable_id("pilot-track-title", f"{rid}:{expected_title}"),
                     "recording", rid, "pilot_album_track_title", expected_title,
                     title_source_id, title_source_url, title_source_locator,
                     title_confidence, title_status, title_notes),
                )
                if row is not None:
                    # Preserve the reissue track appearance, but point it at the pilot's
                    # local performance identity when MusicBrainz cannot safely identify it.
                    reference_release_id = stable_id("release", str(release["id"]))
                    db.execute("""UPDATE release_track SET recording_id=?,track_title=?,
                        duration_ms=COALESCE(duration_ms,?)
                        WHERE release_id=? AND disc_number=? AND track_number=? AND recording_id IS NULL""",
                        (rid,expected_title,(row["track"] or {}).get("length"),
                         reference_release_id,row["disc"],row["number"]))
                if original_release_id and original_release_id != stable_id("release", str(release["id"])):
                    original_duration = (
                        int(duration_override.get("duration_ms"))
                        if duration_override and duration_override.get("duration_ms")
                        else release_track_duration_ms(row)
                    )
                    if original_duration is None:
                        raw_duration = (recording or {}).get("length")
                        try:
                            original_duration = int(raw_duration) if raw_duration and int(raw_duration) > 0 else None
                        except (TypeError, ValueError):
                            original_duration = None
                    import_original_release_track(
                        db, album, original_release_id, rid, expected_title,
                        expected_index, original_duration, unlisted_override
                    )
                if synthetic_track and not original_release_id:
                    release_id = stable_id("release", str(release["id"]))
                    used = {x[0] for x in db.execute(
                        "SELECT track_number FROM release_track WHERE release_id=? AND disc_number=1",
                        (release_id,),
                    )}
                    position = expected_index
                    while position in used:
                        position += 1
                    duration = (recording or {}).get("length")
                    try:
                        duration = int(duration) if duration and int(duration) > 0 else None
                    except (TypeError, ValueError):
                        duration = None
                    db.execute(
                        """INSERT OR IGNORE INTO release_track
                           (id,release_id,recording_id,disc_number,track_number,track_title,duration_ms)
                           VALUES(?,?,?,1,?,?,?)""",
                        (stable_id("release-track", f"{release['id']}:1:{position}"),
                         release_id, rid, position, expected_title, duration),
                    )
                    db.execute(
                        """INSERT OR IGNORE INTO source_assertion
                           (id,entity_type,entity_id,field_name,asserted_value,source_id,
                            source_url,source_locator,confidence,assertion_status,notes)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (stable_id("pilot-wikipedia-track", f"{release['id']}:{position}:{expected_title}"),
                         "release", release_id, "tracklist_entry",
                         json.dumps({"title": expected_title, "position": position,
                                     "recordingId": recording.get("id") if recording else None,
                                     "localRecordingId": rid if provisional else None}),
                         "wikipedia", album["source_page"], f"Original album tracklist, position {expected_index}",
                         "medium", "candidate",
                         "Tracklist position/title sourced from the approved Wikipedia album article; "
                         + ("local provisional performance identity pending external match." if provisional
                            else "recording candidate separately matched in MusicBrainz.")),
                    )
                total += 1
            print(f"Imported {album['album']}: {len(album['tracks'])} original-program tracks; MusicBrainz release {release['id']}.")
            db.commit()
    if total != expected:
        raise RuntimeError(f"Pilot invariant failed: expected {expected} track rows, imported {total}.")
    print(f"Pilot inventory complete: {total} expected album-track appearances across {len(manifest['albums'])} albums.")


if __name__ == "__main__":
    main()
