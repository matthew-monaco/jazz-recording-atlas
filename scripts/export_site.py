#!/usr/bin/env python3
"""Export recording and musical-work metadata to the frontend search contract."""
from __future__ import annotations
import argparse, json, re, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def aliases_for(db: sqlite3.Connection, person_id: str) -> list[str]:
    return [row[0] for row in db.execute(
        "SELECT alias FROM person_alias WHERE person_id=? ORDER BY alias COLLATE NOCASE",
        (person_id,),
    )]



def field_evidence_for(db: sqlite3.Connection, entity_type: str, entity_id: str, cache: dict | None = None) -> list[dict]:
    """Export field-specific source assertions without promoting candidate values."""
    cache_key = (entity_type, entity_id)
    if cache is not None and cache_key in cache:
        return cache[cache_key]
    rows = db.execute(
        """SELECT sa.field_name,sa.asserted_value,sa.source_url,sa.source_locator,
                  sa.confidence,sa.assertion_status,sa.observed_at,sa.notes,s.name AS source
           FROM source_assertion sa JOIN source s ON s.id=sa.source_id
           WHERE sa.entity_type=? AND sa.entity_id=?
           ORDER BY sa.field_name,s.name,sa.observed_at""",
        (entity_type, entity_id),
    )
    result = [
        {
            "field": row["field_name"], "value": row["asserted_value"],
            "source": row["source"], "url": row["source_url"],
            "locator": row["source_locator"], "confidence": row["confidence"],
            "status": row["assertion_status"], "observedAt": row["observed_at"],
            "notes": row["notes"],
        }
        for row in rows
    ]
    if cache is not None:
        cache[cache_key] = result
    return result


def evidence_confidence(evidence: list[dict], field: str, value: str | None) -> str:
    if not value:
        return "unknown"
    matching=[item for item in evidence if item.get("field")==field and item.get("value")==value]
    accepted=[item for item in matching if item.get("status")=="accepted"]
    pool=accepted or matching
    rank={"unknown":0,"low":1,"medium":2,"high":3}
    return max((item.get("confidence","unknown") for item in pool),key=lambda x:rank.get(x,0),default="unknown")


def life_dates(birth: str | None, death: str | None) -> str:
    if not birth and not death:
        return ""
    return "(" + (birth or "????")[:4] + "–" + (death or "")[:4] + ")"


def canonical_instrument_name(name: str) -> str:
    key=re.sub(r"[^a-z0-9]+"," ",str(name or "").casefold()).strip()
    if key in {"bass","double bass","upright bass","acoustic bass"}:
        return "double bass"
    if key in {"drums","drum set","drum kit","drums drum set"}:
        return "drums (drum set)"
    return str(name or "").strip()


def release_labels_for(db: sqlite3.Connection, release_id: str, cache: dict) -> list[dict]:
    if release_id not in cache:
        cache[release_id] = [
            {"name": row[0], "catalogNumber": row[1], "discogsLabelId": row[2], "source": row[3]}
            for row in db.execute(
                """SELECT rl.name,rl.catalog_number,rl.discogs_label_id,s.name
                   FROM release_label rl LEFT JOIN source s ON s.id=rl.source_id
                   WHERE rl.release_id=? ORDER BY rl.name COLLATE NOCASE,rl.catalog_number""",
                (release_id,),
            )
        ]
    return cache[release_id]


def release_identifiers_for(db: sqlite3.Connection, release_id: str, cache: dict) -> list[dict]:
    if release_id not in cache:
        cache[release_id] = [
            {"type": row[0], "value": row[1], "description": row[2], "source": row[3]}
            for row in db.execute(
                """SELECT ri.identifier_type,ri.value,ri.description,s.name
                   FROM release_identifier ri LEFT JOIN source s ON s.id=ri.source_id
                   WHERE ri.release_id=? ORDER BY ri.identifier_type,ri.value""",
                (release_id,),
            )
        ]
    return cache[release_id]


def release_artist_credits_for(db: sqlite3.Connection, release_id: str) -> list[dict]:
    return [
        {
            "name": row["credited_name"], "entityType": row["artist_type"],
            "personId": row["person_id"], "groupId": row["group_id"],
            "sourceStatus": row["source_status"],
        }
        for row in db.execute(
            """SELECT credited_name,artist_type,person_id,group_id,source_status
               FROM release_artist_credit WHERE release_id=? ORDER BY display_order,credited_name""",
            (release_id,),
        )
    ]


def credit_evidence_for(db: sqlite3.Connection, recording_id: str, person_id: str, credited_as: str | None, role_note: str | None) -> list[dict]:
    """Return source assertions that support this specific candidate performer credit."""
    if not credited_as:
        return []
    evidence = []
    rows = db.execute(
        """SELECT s.name,sa.source_url,sa.source_locator,sa.confidence,
                  sa.assertion_status,sa.notes,sa.asserted_value,sa.field_name
           FROM source_assertion sa JOIN source s ON s.id=sa.source_id
           WHERE sa.entity_type='recording' AND sa.entity_id=?
             AND sa.field_name IN ('performer_credit','session_inherited_performer')
           ORDER BY s.name,sa.source_locator""",
        (recording_id,),
    )
    for row in rows:
        try:
            asserted = json.loads(row["asserted_value"])
        except (TypeError, json.JSONDecodeError):
            continue
        if row["field_name"] == "session_inherited_performer":
            if asserted.get("name") != credited_as:
                continue
            instrument = asserted.get("instrument") or ""
            expected_note = f"Session-inherited: {instrument}" if instrument else "Session-inherited"
            if role_note and role_note != expected_note:
                continue
            evidence.append({
                "source": row["name"], "url": row["source_url"],
                "locator": row["source_locator"], "confidence": row["confidence"],
                "status": row["assertion_status"], "notes": row["notes"],
            })
            continue
        if asserted.get("person") != credited_as:
            continue
        if role_note and asserted.get("role") != role_note:
            continue
        asserted_person_id = asserted.get("person_id")
        discogs_artist_id = asserted.get("discogs_artist_id")
        if asserted_person_id:
            if asserted_person_id != person_id:
                continue
        elif discogs_artist_id:
            mapped = db.execute(
                "SELECT entity_id FROM external_identifier WHERE entity_type='person' AND namespace='discogs-artist' AND external_id=?",
                (str(discogs_artist_id),),
            ).fetchone()
            if not mapped or mapped[0] != person_id:
                continue
        else:
            # Legacy name-only assertions are safe only when the credited name and
            # role identify one person on this recording. Never spread evidence
            # across homonyms.
            matches = db.execute(
                """SELECT COUNT(DISTINCT person_id) FROM recording_credit
                   WHERE recording_id=? AND credit_type='performer'
                     AND credited_as=? AND COALESCE(role_note,'')=COALESCE(?,'')""",
                (recording_id, credited_as, role_note),
            ).fetchone()[0]
            if matches != 1:
                continue
        evidence.append({
            "source": row["name"], "url": row["source_url"],
            "locator": row["source_locator"], "confidence": row["confidence"],
            "status": row["assertion_status"], "notes": row["notes"],
        })
    return evidence


def personnel_applies_to_track(applicability: str | None, track_title: str) -> bool:
    """Interpret explicit track-only / except-on notes without applying live-version exceptions to studio tracks."""
    if not applicability:
        return True
    text = applicability.strip().casefold()
    def n(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()
    if text.startswith("on "):
        names = [part.strip() for part in re.split(r"\s+and\s+", text[3:].removesuffix(" only"))]
        return n(track_title) in {n(name) for name in names}
    if text.startswith("except on "):
        names = [part.strip() for part in re.split(r"\\s+and\\s+", text[len("except on "):])]
        return n(track_title) not in {n(name) for name in names}
    return True


def session_evidence_for(db: sqlite3.Connection, recording_id: str) -> list[dict]:
    """Export session-level source leads without converting rosters into track credits."""
    rows = db.execute(
        """SELECT rs.id AS session_id,rs.session_date,rs.session_date_precision,
                  rs.location,rs.venue,rs.label,rs.leader,rs.personnel_raw,rs.notes_raw,rs.report_metadata,
                  rs.confidence,rs.review_status,rs.source_url,rs.source_locator,
                  src.name AS source_name,
                  rst.source_track_title,rst.track_position,rst.source_locator AS track_locator,
                  rst.source_duration_ms,rst.composer_text,rst.performance_notes,rst.matrix_text,rst.issue_text,
                  rst.match_status,rst.match_rationale
           FROM recording_session_track rst
           JOIN recording_session rs ON rs.id=rst.session_id
           JOIN source src ON src.id=rs.source_id
           WHERE rst.recording_id=?
           ORDER BY rs.session_date,rs.leader,rst.track_position,rst.source_track_title""",
        (recording_id,),
    )
    evidence = []
    for item in rows:
        try:
            notes = json.loads(item["notes_raw"] or "[]")
        except (TypeError, json.JSONDecodeError):
            notes = []
        try:
            performance_notes = json.loads(item["performance_notes"] or "[]")
        except (TypeError, json.JSONDecodeError):
            performance_notes = []
        personnel_rows = db.execute(
            """SELECT person_id,person_name,instrument,applicability_text,source_status,display_order
               FROM recording_session_personnel WHERE session_id=?
               ORDER BY display_order,person_name""",
            (item["session_id"],),
        ).fetchall()
        personnel_entries = [
            {"personId": p["person_id"], "name": p["person_name"],
             "instrument": p["instrument"], "applicability": p["applicability_text"],
             "appliesToTrack": personnel_applies_to_track(p["applicability_text"], item["source_track_title"]),
             "sourceStatus": p["source_status"]}
            for p in personnel_rows
        ]
        evidence.append({
            "sessionId": item["session_id"],
            "personnelEntries": personnel_entries,
            "date": item["session_date"],
            "datePrecision": item["session_date_precision"],
            "location": item["location"],
            "venue": item["venue"],
            "label": item["label"],
            "leader": item["leader"],
            "personnelRoster": item["personnel_raw"],
            "sessionNotes": notes,
            "reportMetadata": json.loads(item["report_metadata"] or "{}"),
            "source": item["source_name"],
            "sourceUrl": item["source_url"],
            "sourceLocator": item["source_locator"],
            "trackTitle": item["source_track_title"],
            "trackPosition": item["track_position"],
            "trackLocator": item["track_locator"],
            "matrixText": item["matrix_text"],
            "issueReferences": json.loads(item["issue_text"] or "[]"),
            "sourceDurationSeconds": round(item["source_duration_ms"] / 1000) if item["source_duration_ms"] else None,
            "composerText": item["composer_text"],
            "performanceNotes": performance_notes,
            "confidence": item["confidence"],
            "reviewStatus": item["review_status"],
            "matchStatus": item["match_status"],
            "matchRationale": item["match_rationale"],
        })
    return evidence

def wikipedia_evidence_for_recording(db: sqlite3.Connection, recording_id: str) -> list[dict]:
    """Export release-scoped Wikipedia candidates only when a release track maps to this recording."""
    rows = db.execute(
        """SELECT wa.page_title,wa.page_id,wa.revision_id,wa.revision_timestamp,
                  wa.retrieved_at,wa.source_url,wa.album_title,wa.artist_text,
                  wa.released_text,wa.recorded_text,wa.studio_text,wa.venue_text,
                  wa.genre_text,wa.label_text,wa.producer_text,wa.album_fields_json,
                  wa.section_citations_json,wa.match_status AS album_match_status,
                  r.title AS release_title,wt.track_number,wt.tracklist_index,wt.tracklist_template,wt.template_index,
                  wt.track_title,wt.length_text,wt.duration_ms,wt.writer_text,
                  wt.lyrics_text,wt.music_text,wt.arranger_text,wt.extra_text,
                  wt.note_text,wt.section_citations_json AS track_citations,
                  wt.match_status AS track_match_status,wt.match_rationale
           FROM wikipedia_track_evidence wt
           JOIN wikipedia_album_evidence wa ON wa.id=wt.album_evidence_id
           JOIN release_track rt ON rt.id=wt.release_track_id
           JOIN release r ON r.id=wa.release_id
           WHERE rt.recording_id=?
           ORDER BY wa.page_title,wt.tracklist_index,wt.track_number""",
        (recording_id,),
    )
    evidence = []
    for item in rows:
        evidence.append({
            "source": {
                "pageTitle": item["page_title"],
                "pageId": item["page_id"],
                "revisionId": item["revision_id"],
                "revisionTimestamp": item["revision_timestamp"],
                "retrievedAt": item["retrieved_at"],
                "url": item["source_url"],
                "license": "CC BY-SA 4.0",
            },
            "releaseContext": {
                "releaseTitle": item["release_title"],
                "albumTitle": item["album_title"],
                "artist": item["artist_text"],
                "released": item["released_text"],
                "recordedPeriod": item["recorded_text"],
                "studio": item["studio_text"],
                "venue": item["venue_text"],
                "genre": item["genre_text"],
                "label": item["label_text"],
                "producer": item["producer_text"],
                "fields": json.loads(item["album_fields_json"] or "{}"),
                "citations": json.loads(item["section_citations_json"] or "{}"),
                "matchStatus": item["album_match_status"],
            },
            "trackContext": {
                "trackNumber": item["track_number"],
                "tracklistIndex": item["tracklist_index"],
                "tracklistTemplate": item["tracklist_template"],
                "templateIndex": item["template_index"],
                "title": item["track_title"],
                "releaseTrackLength": item["length_text"],
                "releaseTrackDurationMs": item["duration_ms"],
                "writerText": item["writer_text"],
                "lyricistText": item["lyrics_text"],
                "composerText": item["music_text"],
                "arrangerText": item["arranger_text"],
                "extra": item["extra_text"],
                "note": item["note_text"],
                "citations": json.loads(item["track_citations"] or "[]"),
                "matchStatus": item["track_match_status"],
                "matchRationale": item["match_rationale"],
            },
            "scopeNotes": [
                "Release-context fields describe the album/edition, not this recording session.",
                "Track duration is specific to this release track and does not replace canonical recording duration.",
                "Writer, composer, lyricist, and arranger strings are candidate track evidence, not accepted work/person credits.",
            ],
        })
    return evidence

def export_catalog(db: sqlite3.Connection, include_candidates: bool = False) -> list[dict]:
    db.row_factory = sqlite3.Row
    statuses = ("verified", "needs_review", "candidate") if include_candidates else ("verified",)
    marks = ",".join("?" for _ in statuses)
    output = []
    release_label_cache = {}
    release_identifier_cache = {}
    release_field_evidence_cache = {}
    recordings = db.execute(
        "SELECT r.*,g.name AS group_name FROM recording r "
        "LEFT JOIN musical_group g ON g.id=r.group_id "
        "WHERE r.review_status IN (" + marks + ") "
        "ORDER BY r.canonical_title COLLATE NOCASE",
        statuses,
    )
    for row in recordings:
        credits = []
        credit_sql = """SELECT rc.*,p.canonical_name,p.birth_date,p.death_date,
                        GROUP_CONCAT(i.name,'|') instruments
                        FROM recording_credit rc JOIN person p ON p.id=rc.person_id
                        LEFT JOIN recording_credit_instrument rci ON rci.credit_id=rc.id
                        LEFT JOIN instrument i ON i.id=rci.instrument_id
                        WHERE rc.recording_id=? GROUP BY rc.id ORDER BY rc.display_order"""
        for credit in db.execute(credit_sql, (row["id"],)):
            credits.append({
                "personId": credit["person_id"],
                "name": credit["canonical_name"],
                "aliases": aliases_for(db, credit["person_id"]),
                "lifeDates": life_dates(credit["birth_date"], credit["death_date"]),
                "instruments": sorted({canonical_instrument_name(x) for x in credit["instruments"].split("|") if x}) if credit["instruments"] else [],
                "creditType": credit["credit_type"],
                "sourceStatus": credit["source_status"],
                "sourceEvidence": credit_evidence_for(db, row["id"], credit["person_id"], credit["credited_as"], credit["role_note"]),
            })

        # A performance can realize one or more musical works. Keep composition
        # credits attached to each work rather than flattening them into personnel.
        works = []
        linked_works = db.execute(
            """SELECT mw.id,mw.canonical_title,rw.work_order
               FROM recording_work rw JOIN musical_work mw ON mw.id=rw.work_id
               WHERE rw.recording_id=? ORDER BY rw.work_order,mw.canonical_title""",
            (row["id"],),
        )
        for work in linked_works:
            work_credits = []
            work_credit_sql = """SELECT wc.person_id,wc.role,wc.source_status,
                                 p.canonical_name,p.birth_date,p.death_date
                                 FROM work_credit wc JOIN person p ON p.id=wc.person_id
                                 WHERE wc.work_id=? ORDER BY wc.role,p.canonical_name"""
            for credit in db.execute(work_credit_sql, (work["id"],)):
                work_credits.append({
                    "personId": credit["person_id"],
                    "name": credit["canonical_name"],
                    "aliases": aliases_for(db, credit["person_id"]),
                    "lifeDates": life_dates(credit["birth_date"], credit["death_date"]),
                    "role": credit["role"],
                    "sourceStatus": credit["source_status"],
                })
            works.append({"id": work["id"], "title": work["canonical_title"], "credits": work_credits})

        spotify = db.execute(
            "SELECT * FROM spotify_match WHERE recording_id=?", (row["id"],)
        ).fetchone()
        # Prefer a direct, source-backed MusicBrainz URL relationship over a
        # heuristic Spotify Search result. Keep the original match row intact.
        spotify_links = db.execute(
            """SELECT DISTINCT external_id FROM recording_identifier_observation
               WHERE recording_id=? AND namespace='spotify-track'
               ORDER BY external_id""",
            (row["id"],),
        ).fetchall()
        # Preserve an existing confirmed match. Use the curated MusicBrainz URL
        # only as a fallback when the Spotify Search match is not confirmed.
        spotify_link_id = (
            spotify_links[0]["external_id"] if len(spotify_links) == 1 else None
        )
        cached_isrc_query = (
            re.fullmatch(r"isrc:([A-Z0-9]+)", str(spotify["query_used"] or ""), re.IGNORECASE)
            if spotify else None
        )
        cached_match_has_current_isrc = bool(
            cached_isrc_query and db.execute(
                """SELECT 1 FROM recording_identifier_observation
                   WHERE recording_id=? AND namespace='isrc' AND UPPER(external_id)=?
                   LIMIT 1""",
                (row["id"], cached_isrc_query.group(1).upper()),
            ).fetchone()
        )
        # When MusicBrainz links several Spotify tracks, an old title-based
        # match cannot resolve that ambiguity. Preserve only a match backed by
        # an exact ISRC that is still present on this recording.
        existing_spotify_match = bool(
            spotify and spotify["match_status"] == "matched" and spotify["spotify_track_id"]
            and (len(spotify_links) <= 1 or cached_match_has_current_isrc)
        )
        spotify_track_id = (
            spotify["spotify_track_id"] if existing_spotify_match
            else (None if len(spotify_links) > 1
                  else (spotify_link_id if spotify_link_id
                        else (spotify["spotify_track_id"] if spotify else None)))
        )
        spotify_url = (
            f"https://open.spotify.com/track/{spotify_track_id}"
            if spotify_track_id else (spotify["spotify_url"] if spotify else None)
        )
        spotify_status = (
            "matched" if existing_spotify_match or spotify_link_id
            else ("needs_review" if len(spotify_links) > 1
                  else (spotify["match_status"] if spotify else "pending"))
        )
        genres = [g[0] for g in db.execute(
            """SELECT genre.name FROM recording_genre
               JOIN genre ON genre.id=recording_genre.genre_id
               WHERE recording_genre.recording_id=? ORDER BY genre.name""", (row["id"],)
        )]
        provenance = [src[0] for src in db.execute(
            """SELECT DISTINCT source.name FROM source_assertion
               JOIN source ON source.id=source_assertion.source_id
               WHERE source_assertion.entity_type=? AND source_assertion.entity_id=?
               ORDER BY source.name""", ("recording", row["id"])
        )]
        artist_credits = []
        artist_credit_sql = """SELECT rac.*,g.name AS group_name
                               FROM recording_artist_credit rac
                               LEFT JOIN musical_group g ON g.id=rac.group_id
                               WHERE rac.recording_id=? ORDER BY rac.display_order"""
        group_names = []
        for credit in db.execute(artist_credit_sql, (row["id"],)):
            artist_credits.append({
                "name": credit["credited_name"], "entityType": credit["artist_type"],
                "personId": credit["person_id"], "groupId": credit["group_id"],
                "sourceStatus": credit["source_status"],
            })
            if credit["artist_type"] == "group" and credit["group_name"]:
                group_names.append(credit["group_name"])
        if row["group_name"] and row["group_name"] not in group_names:
            group_names.insert(0, row["group_name"])

        external_identifiers = [
            {"namespace": item["namespace"], "value": item["external_id"]}
            for item in db.execute(
                """SELECT namespace,external_id FROM external_identifier
                   WHERE entity_type='recording' AND entity_id=?
                   UNION
                   SELECT namespace,external_id FROM recording_identifier_observation
                   WHERE recording_id=?
                   ORDER BY namespace,external_id""", (row["id"], row["id"])
            )
        ]

        release_appearances = [
            {
                "releaseId": item["release_id"], "title": item["release_title"],
                "artistCredits": release_artist_credits_for(db, item["release_id"]),
                "position": item["position"],
                "genres": item["genres"].split("|") if item["genres"] else [],
                "styles": item["styles"].split("|") if item["styles"] else [],
                "labels": release_labels_for(db, item["release_id"], release_label_cache),
                "identifiers": release_identifiers_for(db, item["release_id"], release_identifier_cache),
                "fieldEvidence": field_evidence_for(db, "release", item["release_id"], release_field_evidence_cache),
                "date": item["release_date"], "datePrecision": item["release_date_precision"],
                "label": item["release_label"], "catalogNumber": item["catalog_number"],
                "format": item["release_format"], "country": item["country"],
                "discNumber": item["disc_number"], "trackNumber": item["track_number"],
                "trackTitle": item["track_title"],
                "durationSeconds": round(item["duration_ms"] / 1000) if item["duration_ms"] else None,
                "releaseFamilyId": item["family_id"],
                "releaseFamilyTitle": item["family_title"],
                "releaseFamilyOriginalReleaseId": item["family_original_release_id"],
                "releaseFamilyStatus": item["family_status"],
                "releaseFamilyMemberStatus": item["member_status"],
                "releaseFamilyEditionType": item["edition_type"],
                "releaseFamilySource": item["family_source"],
                "releaseFamilySourceUrl": item["family_source_url"],
                "releaseFamilySourceLocator": item["family_source_locator"],
            }
            for item in db.execute(
                """SELECT r.id AS release_id,r.title AS release_title,r.release_date,
                          r.release_date_precision,r.label AS release_label,r.catalog_number,
                          r.format AS release_format,r.country,rt.disc_number,rt.track_number,
                          rt.track_title,rt.duration_ms,rt.position,
                          rf.id AS family_id,rf.title AS family_title,
                          rf.original_release_id AS family_original_release_id,
                          rf.original_tracklist_status AS original_tracklist_status,
                          CASE WHEN rf.review_status='verified'
                                  AND rf.original_tracklist_status='verified'
                                  AND EXISTS (SELECT 1 FROM release_track original_track
                                              WHERE original_track.release_id=rf.original_release_id)
                                  AND NOT EXISTS (SELECT 1 FROM release_track unlinked_original_track
                                                  WHERE unlinked_original_track.release_id=rf.original_release_id
                                                    AND unlinked_original_track.recording_id IS NULL)
                                  AND original_member.review_status='verified'
                                  AND original_member.tracklist_status='verified'
                                  AND original_member.source_id IS NOT NULL
                                  AND COALESCE(original_member.source_url,'')<>''
                                  AND COALESCE(original_member.source_locator,'')<>''
                             THEN 'verified' ELSE rf.review_status END AS family_status,
                          CASE WHEN rfm.review_status='verified'
                                  AND rfm.tracklist_status='verified'
                                  AND rfm.source_id IS NOT NULL
                                  AND COALESCE(rfm.source_url,'')<>''
                                  AND COALESCE(rfm.source_locator,'')<>''
                             THEN 'verified' ELSE rfm.review_status END AS member_status,
                          rfm.tracklist_status AS member_tracklist_status,
                          rfm.edition_type,
                          src.name AS family_source,rfm.source_url AS family_source_url,
                          rfm.source_locator AS family_source_locator,
                          (SELECT GROUP_CONCAT(tag, '|') FROM release_tag WHERE release_id=r.id AND tag_type='genre') AS genres,
                          (SELECT GROUP_CONCAT(tag, '|') FROM release_tag WHERE release_id=r.id AND tag_type='style') AS styles
                   FROM release_track rt JOIN release r ON r.id=rt.release_id
                   LEFT JOIN release_family_member rfm ON rfm.release_id=r.id
                   LEFT JOIN release_family rf ON rf.id=rfm.family_id
                   LEFT JOIN release_family_member original_member
                     ON original_member.family_id=rf.id
                    AND original_member.release_id=rf.original_release_id
                   LEFT JOIN source src ON src.id=rfm.source_id
                   WHERE rt.recording_id=?
                   ORDER BY CASE WHEN r.release_date IS NULL THEN 1 ELSE 0 END,
                            r.release_date,rt.disc_number,rt.track_number,r.title COLLATE NOCASE""",
                (row["id"],)
            )
        ]

        recording_field_evidence=field_evidence_for(db, "recording", row["id"])
        earliest_value=row["earliest_release_date"]
        earliest_precision=row["earliest_release_precision"]
        earliest_assertions=[e for e in recording_field_evidence
                             if e.get("field")=="earliest_release_date" and e.get("value")]
        accepted_years={str(e["value"])[:4] for e in earliest_assertions
                        if e.get("status") in ("accepted","verified")}
        explicit_issue_years={str(e["value"])[:4] for e in earliest_assertions
                              if not str(e.get("locator") or "").startswith("release-track:")}
        release_track_years={str(e["value"])[:4] for e in earliest_assertions
                             if str(e.get("locator") or "").startswith("release-track:")}
        # Later reissues naturally have later years and are not evidence of a
        # conflict. Suppress the canonical earliest date only when a source
        # explicitly describing the original issue disagrees with a release-track
        # date (as with the disputed BLP 4003 date for Moanin').
        if not accepted_years and explicit_issue_years and any(
            year not in explicit_issue_years for year in release_track_years
        ):
            earliest_value=None
            earliest_precision="unknown"
        # The recording's label is commonly inherited from its original issue,
        # not stored as a property of the performance itself. Prefer the earliest
        # release appearance with an explicit label; retain the per-release labels
        # in releaseAppearances so later reissues remain distinct.
        primary_label=next((item["label"] for item in release_appearances if item.get("label")),None)
        output.append({
            "id": row["id"],
            "fieldEvidence": recording_field_evidence,
            "releaseAppearances": release_appearances,
            "externalIdentifiers": external_identifiers,
            "title": row["canonical_title"],
            "durationSeconds": round(row["duration_ms"] / 1000) if row["duration_ms"] else None,
            "recordingDate": {
                "value": row["recording_date"], "precision": row["recording_date_precision"],
                "confidence": row["recording_date_confidence"],
            },
            "earliestReleaseDate": {
                "value": earliest_value, "precision": earliest_precision,
                "confidence": ("low" if earliest_value is None else evidence_confidence(recording_field_evidence,"earliest_release_date",earliest_value)),
            },
            "groupName": " · ".join(dict.fromkeys(group_names)) or None,
            "artistCredits": artist_credits, "label": row["label"] or primary_label,
            "credits": credits, "works": works, "genres": genres, "provenance": provenance,
            "sessionEvidence": session_evidence_for(db, row["id"]),
            "wikipediaEvidence": wikipedia_evidence_for_recording(db, row["id"]),
            "reviewStatus": row["review_status"],
            "spotify": {
                "status": spotify_status,
                "trackId": spotify_track_id,
                "url": spotify_url,
            },
        })
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--out", default=str(ROOT / "src" / "recordings.json"))
    parser.add_argument("--include-candidates", action="store_true")
    args = parser.parse_args()
    db = sqlite3.connect(args.db)
    try:
        output = export_catalog(db, args.include_candidates)
    finally:
        db.close()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Exported", len(output), "recordings to", out)


if __name__ == "__main__":
    main()
