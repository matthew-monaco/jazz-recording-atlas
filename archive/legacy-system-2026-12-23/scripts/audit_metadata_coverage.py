#!/usr/bin/env python3
"""Field-level metadata coverage audit for the exported recording catalog."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
import sqlite3
from typing import Any


def has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return bool(value)
    return True


def coverage(records: list[dict], field: str, getter) -> dict:
    present_ids = []
    missing_ids = []
    for record in records:
        (present_ids if has_value(getter(record)) else missing_ids).append(record["id"])
    total = len(records)
    present = len(present_ids)
    return {
        "present": present,
        "missing": total - present,
        "coveragePercent": round((present / total) * 100, 1) if total else 0.0,
        "missingRecordingIds": missing_ids[:20],
    }


def audit(records: list[dict]) -> dict:
    if not isinstance(records, list) or not records:
        raise ValueError("Catalog is empty or is not a recording list.")
    if any(not isinstance(r, dict) or not r.get("id") or not r.get("title") for r in records):
        raise ValueError("Every catalog entry must have an id and title.")

    checks = {
        # The five primary catalogue fields are reported explicitly. Album and
        # Year are release-appearance values; they are not recording/session facts.
        "artist": lambda r: (r.get("artistCredits") or next(
            (a.get("artistCredits") for a in (r.get("releaseAppearances") or []) if a.get("artistCredits")),
            []
        )),
        "album": lambda r: [a.get("title") for a in (r.get("releaseAppearances") or []) if has_value(a.get("title"))],
        "year": lambda r: (r.get("earliestReleaseDate") or {}).get("value") or [
            a.get("date") for a in (r.get("releaseAppearances") or []) if has_value(a.get("date"))
        ],
        "track": lambda r: r.get("title"),
        "recordingDate": lambda r: (r.get("recordingDate") or {}).get("value"),
        "earliestReleaseDate": lambda r: (r.get("earliestReleaseDate") or {}).get("value"),
        "duration": lambda r: r.get("durationSeconds"),
        "recordingLocation": lambda r: (r.get("recordingSession") or {}).get("location"),
        "recordingVenueOrStudio": lambda r: (r.get("recordingSession") or {}).get("venue") or (r.get("recordingSession") or {}).get("studio"),
        "performerCredits": lambda r: [
            c for c in (r.get("credits") or [])
            if c.get("creditType") in {"performer", "leader"}
        ],
        "evidencedPerformerCredits": lambda r: [
            c for c in (r.get("credits") or [])
            if c.get("creditType") in {"performer", "leader"} and c.get("sourceEvidence")
        ],
        "instrumentCredits": lambda r: [
            c for c in (r.get("credits") or [])
            if c.get("creditType") in {"performer", "leader"} and c.get("instruments")
        ],
        "composerCredits": lambda r: [
            c for w in (r.get("works") or []) for c in (w.get("credits") or [])
            if c.get("role") == "composer"
        ] or [c for c in (r.get("credits") or []) if c.get("creditType") == "composer"],
        "lyricistCredits": lambda r: [
            c for w in (r.get("works") or []) for c in (w.get("credits") or [])
            if c.get("role") == "lyricist"
        ] or [c for c in (r.get("credits") or []) if c.get("creditType") == "lyricist"],
        "releaseAppearances": lambda r: r.get("releaseAppearances"),
        "releaseTrackPositions": lambda r: [
            a for a in (r.get("releaseAppearances") or []) if has_value(a.get("position"))
        ],
        "label": lambda r: r.get("label") or any(
            has_value(a.get("label")) for a in (r.get("releaseAppearances") or [])
        ),
        "catalogNumber": lambda r: any(
            has_value(a.get("catalogNumber")) for a in (r.get("releaseAppearances") or [])
        ),
        "format": lambda r: any(
            has_value(a.get("format")) for a in (r.get("releaseAppearances") or [])
        ),
        "country": lambda r: any(
            has_value(a.get("country")) for a in (r.get("releaseAppearances") or [])
        ),
        "genres": lambda r: r.get("genres"),
        "provenance": lambda r: r.get("provenance"),
        "spotifyMatch": lambda r: (r.get("spotify") or {}).get("trackId")
            if (r.get("spotify") or {}).get("status") == "matched" else None,
    }
    fields = {name: coverage(records, name, getter) for name, getter in checks.items()}
    for name, report in fields.items():
        report["sourcePriority"] = source_priority(name)

    by_source = Counter()
    field_source_records: dict[str, dict[str, set[str]]] = {}
    for record in records:
        for source in set(record.get("provenance") or []):
            by_source[source] += 1
        for evidence in record.get("fieldEvidence") or []:
            field = evidence.get("field")
            source = evidence.get("source")
            if field and source:
                field_source_records.setdefault(field, {}).setdefault(source, set()).add(record["id"])
        for appearance in record.get("releaseAppearances") or []:
            for evidence in appearance.get("fieldEvidence") or []:
                field = evidence.get("field")
                source = evidence.get("source")
                if field and source:
                    field_source_records.setdefault(field, {}).setdefault(source, set()).add(record["id"])
    field_source_coverage = {
        field: {source: len(ids) for source, ids in sorted(sources.items())}
        for field, sources in sorted(field_source_records.items())
    }

    date_precision = Counter(
        (r.get("recordingDate") or {}).get("precision") or "unknown" for r in records
    )
    release_precision = Counter(
        (r.get("earliestReleaseDate") or {}).get("precision") or "unknown" for r in records
    )
    priorities = sorted(
        ({"field": name, "missing": value["missing"], "coveragePercent": value["coveragePercent"]}
         for name, value in fields.items()),
        key=lambda item: (-item["missing"], item["field"]),
    )
    artist_attribution = Counter()
    for record in records:
        if has_value(record.get("artistCredits")):
            artist_attribution["recordingArtist"] += 1
        elif any(has_value(a.get("artistCredits")) for a in (record.get("releaseAppearances") or [])):
            artist_attribution["releaseArtistFallback"] += 1
        else:
            artist_attribution["missing"] += 1

    return {
        "recordings": len(records),
        "coreArtistAttribution": dict(sorted(artist_attribution.items())),
        "fieldCoverage": fields,
        "largestGaps": priorities,
        "sourceRecordCoverage": dict(sorted(by_source.items())),
        "fieldSourceRecordCoverage": field_source_coverage,
        "recordingDatePrecision": dict(date_precision),
        "earliestReleaseDatePrecision": dict(release_precision),
        "notes": [
            "Coverage describes fields present in the export, not source reliability.",
            "sourceRecordCoverage is record-level; fieldSourceCoverage (when included) reports field-level source assertions.",
            "Release metadata is counted when at least one release appearance supplies the field.",
            "No catalog records are modified by this audit.",
        ],
    }





FIELD_SOURCE_HIERARCHY = {
    "recordingLocation": [
        "Original session documentation and label archives",
        "Institutional catalogues and specialist discographies",
        "Cited secondary album articles as discovery leads",
    ],
    "recordingVenueOrStudio": [
        "Original session logs and liner notes",
        "Label archives and institutional collections",
        "Cited secondary discographies as discovery leads",
    ],
    "evidencedPerformerCredits": [
        "Original session documentation and liner notes",
        "Institutional archives and specialist discographies",
        "JTD for its covered piano-trio subset",
        "Track-scoped Discogs credits with supporting detail",
    ],
    "instrumentCredits": [
        "Original session documentation and liner notes",
        "JTD for its covered piano-trio subset",
        "Track-scoped Discogs instrument credits",
    ],
    "recordingDate": [
        "Original session logs and liner notes",
        "Institutional archives and specialist discographies",
        "Jazz Trio Database (covered piano-trio subset)",
        "MusicBrainz recording relationships as a research lead",
    ],
    "earliestReleaseDate": [
        "MusicBrainz release tracklists",
        "Discogs release appearances",
        "Label catalogs and archival discographies",
    ],
    "duration": [
        "MusicBrainz recording and release-track duration",
        "Discogs matched release-track duration",
        "Spotify track metadata as a cross-check",
    ],
    "performerCredits": [
        "Original session documentation and liner notes",
        "Institutional archives and specialist discographies",
        "Jazz Trio Database (covered piano-trio subset)",
        "Discogs track-specific or explicitly track-ranged credits",
    ],
    "composerCredits": [
        "MusicBrainz work relationships and work credits",
        "Original scores, publisher records and liner notes",
        "Explicit Discogs writer credits",
    ],
    "lyricistCredits": [
        "MusicBrainz work relationships and work credits",
        "Original scores, publisher records and liner notes",
        "Explicit Discogs writer credits",
    ],
    "releaseDate": [
        "MusicBrainz release metadata",
        "Discogs release metadata",
        "Label catalogs and archival discographies",
    ],
    "label": [
        "MusicBrainz exact-release metadata",
        "Discogs release label data",
        "Label catalogs and scans",
    ],
    "catalogNumber": [
        "MusicBrainz exact-release metadata",
        "Discogs release catalog data",
        "Label catalogs and scans",
    ],
    "format": [
        "MusicBrainz exact-release metadata",
        "Discogs release format data",
        "Label catalogs",
    ],
    "country": [
        "MusicBrainz exact-release metadata",
        "Discogs release country data",
        "Label catalogs",
    ],
    "releaseGenre": [
        "Discogs release genres and styles",
        "MusicBrainz tags",
        "Curated specialist classification",
    ],
    "releaseTracklist": [
        "MusicBrainz release media and tracks",
        "Discogs release dump tracklist",
        "Cited label catalogs and secondary album discographies",
    ],
    "releaseTrackPositions": [
        "MusicBrainz release media positions",
        "Discogs track positions",
    ],
    "releaseTrackDurations": [
        "MusicBrainz release track duration",
        "Discogs release track duration",
        "Official liner notes and cited album tracklists",
    ],
    "releaseLabels": [
        "MusicBrainz exact-release label information",
        "Discogs release labels and catalog numbers",
        "Original label catalogs",
    ],
    "releaseIdentifiers": [
        "MusicBrainz release identifiers",
        "Discogs release identifiers (barcodes, matrices and other release-scoped IDs)",
    ],
    "recordingIdentifiers": [
        "MusicBrainz recording IDs and ISRC observations",
        "Discogs identifiers only when recording scope is explicit",
    ],
    "artistCredits": [
        "MusicBrainz recording artist credits",
        "Discogs release artist credits",
    ],
    "artist": [
        "MusicBrainz recording artist credits",
        "First documented album appearance artist as a fallback only",
    ],
    "album": [
        "MusicBrainz release appearances",
        "Discogs matched release appearances",
        "Cited album tracklists",
    ],
    "year": [
        "Earliest known release appearance",
        "MusicBrainz and Discogs release dates",
    ],
    "track": [
        "Canonical recording title",
        "Matched release track title",
    ],
    "personBirthDate": [
        "MusicBrainz artist data",
        "Wikidata",
        "Authority files and institutional biographies",
    ],
    "personDeathDate": [
        "MusicBrainz artist data",
        "Wikidata",
        "Authority files and institutional biographies",
    ],
}


FIELD_SOURCE_IDS = {
    "recordingDate": [
        ("sessionography", "Original session logs and liner notes"),
        ("institutional-archive", "Institutional archives and specialist discographies"),
        ("jazz-trio-database", "Jazz Trio Database"),
    ],
    "earliestReleaseDate": [
        ("musicbrainz-core", "MusicBrainz"),
        ("discogs-data-dump", "Discogs monthly data dump"),
        ("label-catalog", "Label catalogs and archival discographies"),
    ],
    "duration": [
        ("musicbrainz-core", "MusicBrainz"),
        ("discogs-data-dump", "Discogs monthly data dump"),
        ("spotify", "Spotify cross-check"),
    ],
    "performerCredits": [
        ("sessionography", "Original session documentation and liner notes"),
        ("institutional-archive", "Institutional archives and specialist discographies"),
        ("jazz-trio-database", "Jazz Trio Database"),
        ("discogs-data-dump", "Discogs track-scoped credits"),
    ],
    "evidencedPerformerCredits": [
        ("sessionography", "Original session documentation and liner notes"),
        ("institutional-archive", "Institutional archives and specialist discographies"),
        ("jazz-trio-database", "Jazz Trio Database"),
        ("discogs-data-dump", "Discogs track-scoped credits"),
    ],
    "instrumentCredits": [
        ("sessionography", "Original session documentation and liner notes"),
        ("institutional-archive", "Institutional archives and specialist discographies"),
        ("jazz-trio-database", "Jazz Trio Database"),
        ("discogs-data-dump", "Discogs track-scoped instrument credits"),
    ],
    "composerCredits": [
        ("musicbrainz-core", "MusicBrainz work relationships and credits"),
        ("discogs-data-dump", "Explicit Discogs writer credits"),
        ("publisher-records", "Scores and publisher records"),
    ],
    "lyricistCredits": [
        ("musicbrainz-core", "MusicBrainz work relationships and credits"),
        ("discogs-data-dump", "Explicit Discogs writer credits"),
        ("publisher-records", "Scores and publisher records"),
    ],
    "releaseDate": [
        ("musicbrainz-core", "MusicBrainz exact-release metadata"),
        ("discogs-data-dump", "Discogs release metadata"),
        ("label-catalog", "Label catalogs and archival discographies"),
    ],
    "label": [
        ("musicbrainz-core", "MusicBrainz exact-release metadata"),
        ("discogs-data-dump", "Discogs release label data"),
        ("label-catalog", "Label catalogs and scans"),
    ],
    "catalogNumber": [
        ("musicbrainz-core", "MusicBrainz exact-release metadata"),
        ("discogs-data-dump", "Discogs release catalog data"),
        ("label-catalog", "Label catalogs and scans"),
    ],
    "format": [
        ("musicbrainz-core", "MusicBrainz exact-release metadata"),
        ("discogs-data-dump", "Discogs release format data"),
        ("label-catalog", "Label catalogs"),
    ],
    "country": [
        ("musicbrainz-core", "MusicBrainz exact-release metadata"),
        ("discogs-data-dump", "Discogs release country data"),
        ("label-catalog", "Label catalogs"),
    ],
    "genres": [
        ("discogs-data-dump", "Discogs release genres and styles"),
        ("musicbrainz-core", "MusicBrainz tags"),
    ],
    "releaseGenre": [
        ("discogs-data-dump", "Discogs release genres and styles"),
        ("musicbrainz-core", "MusicBrainz tags"),
    ],
    "releaseTracklist": [
        ("musicbrainz-core", "MusicBrainz release media and tracks"),
        ("discogs-data-dump", "Discogs release dump tracklist"),
        ("wikipedia-cited", "Cited secondary album discographies"),
    ],
    "releaseTrackPositions": [
        ("musicbrainz-core", "MusicBrainz release media positions"),
        ("discogs-data-dump", "Discogs track positions"),
    ],
    "releaseTrackDurations": [
        ("musicbrainz-core", "MusicBrainz release track duration"),
        ("discogs-data-dump", "Discogs release track duration"),
        ("wikipedia-cited", "Cited album tracklists"),
    ],
    "releaseLabels": [
        ("musicbrainz-core", "MusicBrainz exact-release label information"),
        ("discogs-data-dump", "Discogs release labels and catalog numbers"),
        ("label-catalog", "Original label catalogs"),
    ],
    "releaseIdentifiers": [
        ("musicbrainz-core", "MusicBrainz release identifiers"),
        ("discogs-data-dump", "Discogs release identifiers"),
    ],
    "recordingIdentifiers": [
        ("musicbrainz-core", "MusicBrainz recording IDs and ISRC observations"),
        ("discogs-data-dump", "Discogs recording-scoped identifiers"),
    ],
    "artistCredits": [
        ("musicbrainz-core", "MusicBrainz recording artist credits"),
        ("discogs-data-dump", "Discogs release artist credits"),
    ],
    "personBirthDate": [
        ("musicbrainz-core", "MusicBrainz artist data"),
        ("wikidata", "Wikidata"),
        ("authority-file", "Authority files and institutional biographies"),
    ],
    "personDeathDate": [
        ("musicbrainz-core", "MusicBrainz artist data"),
        ("wikidata", "Wikidata"),
        ("authority-file", "Authority files and institutional biographies"),
    ],
    "recordingLocation": [
        ("sessionography", "Original session documentation"),
        ("institutional-archive", "Institutional catalogues"),
        ("wikipedia-cited", "Cited secondary sources as discovery leads"),
    ],
    "recordingVenueOrStudio": [
        ("sessionography", "Original session logs and liner notes"),
        ("institutional-archive", "Label archives and institutional collections"),
        ("wikipedia-cited", "Cited secondary discographies as discovery leads"),
    ],
}


INTEGRATED_SOURCE_IDS = {"musicbrainz-core", "jazz-trio-database", "discogs-data-dump", "wikidata", "spotify"}


def source_priority(field: str) -> list[dict]:
    """Return stable source identifiers and whether each source is integrated."""
    return [
        {
            "sourceId": source_id,
            "source": source_name,
            "priority": index + 1,
            "status": "integrated" if source_id in INTEGRATED_SOURCE_IDS else "planned",
        }
        for index, (source_id, source_name) in enumerate(FIELD_SOURCE_IDS.get(field, []))
    ]


def audit_database(db: sqlite3.Connection) -> dict:
    """Audit canonical field values against field-level source assertions."""
    db.row_factory = sqlite3.Row
    specs = [
        ("recordingDate", "recording", "recording", "recording_date IS NOT NULL", ["recording_date"]),
        ("earliestReleaseDate", "recording", "recording", "earliest_release_date IS NOT NULL", ["earliest_release_date"]),
        ("duration", "recording", "recording", "duration_ms IS NOT NULL", ["duration_ms"]),
        ("performerCredits", "recording", "recording",
         "EXISTS (SELECT 1 FROM recording_credit rc WHERE rc.recording_id=recording.id AND rc.credit_type IN ('performer','leader'))",
         ["performer_credit", "leader_credit"]),
        ("composerCredits", "work", "musical_work",
         "EXISTS (SELECT 1 FROM work_credit wc WHERE wc.work_id=musical_work.id AND wc.role='composer')",
         ["composer"]),
        ("lyricistCredits", "work", "musical_work",
         "EXISTS (SELECT 1 FROM work_credit wc WHERE wc.work_id=musical_work.id AND wc.role='lyricist')",
         ["lyricist"]),
        ("releaseAppearances", "recording", "recording",
         "EXISTS (SELECT 1 FROM release_track rt WHERE rt.recording_id=recording.id)", ["release_appearance"]),
        ("releaseDate", "release", "release", "release_date IS NOT NULL", ["release_date"]),
        ("label", "release", "release", "label IS NOT NULL AND TRIM(label)<>''", ["label"]),
        ("catalogNumber", "release", "release", "catalog_number IS NOT NULL AND TRIM(catalog_number)<>''", ["catalog_number"]),
        ("format", "release", "release", "format IS NOT NULL AND TRIM(format)<>''", ["format"]),
        ("country", "release", "release", "country IS NOT NULL AND TRIM(country)<>''", ["country"]),
        ("releaseGenre", "release", "release",
         "EXISTS (SELECT 1 FROM release_tag rtg WHERE rtg.release_id=release.id AND rtg.tag_type IN ('genre','style'))",
         ["genre", "style"]),
        ("releaseTracklist", "release", "release", "EXISTS (SELECT 1 FROM release_track rt WHERE rt.release_id=release.id)", []),
        ("releaseTrackPositions", "release_track", "release_track", "position IS NOT NULL AND TRIM(position)<>''", []),
        ("releaseTrackDurations", "release_track", "release_track", "duration_ms IS NOT NULL", []),
        ("releaseLabels", "release", "release", "EXISTS (SELECT 1 FROM release_label rl WHERE rl.release_id=release.id)", []),
        ("releaseIdentifiers", "release", "release", "EXISTS (SELECT 1 FROM release_identifier ri WHERE ri.release_id=release.id)", []),
        ("recordingIdentifiers", "recording", "recording", "EXISTS (SELECT 1 FROM recording_identifier_observation rio WHERE rio.recording_id=recording.id) OR EXISTS (SELECT 1 FROM external_identifier xi WHERE xi.entity_type='recording' AND xi.entity_id=recording.id)", []),
        ("artistCredits", "recording", "recording", "EXISTS (SELECT 1 FROM recording_artist_credit rac WHERE rac.recording_id=recording.id)", []),
        ("personBirthDate", "person", "person", "birth_date IS NOT NULL", ["birth_date"]),
        ("personDeathDate", "person", "person", "death_date IS NOT NULL", ["death_date"]),
    ]
    report = {}
    for field, entity_type, table, predicate, assertion_fields in specs:
        total = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        populated = db.execute(f"SELECT COUNT(*) FROM {table} WHERE {predicate}").fetchone()[0]
        if assertion_fields:
            marks = ",".join("?" for _ in assertion_fields)
            source_rows = db.execute(
                f"""SELECT s.name,COUNT(DISTINCT sa.entity_id)
                    FROM source_assertion sa JOIN source s ON s.id=sa.source_id
                    WHERE sa.entity_type=? AND sa.field_name IN ({marks})
                    GROUP BY s.name ORDER BY s.name""",
                (entity_type, *assertion_fields),
            ).fetchall()
            status_rows = db.execute(
                f"""SELECT assertion_status,COUNT(*)
                    FROM source_assertion
                    WHERE entity_type=? AND field_name IN ({marks})
                    GROUP BY assertion_status ORDER BY assertion_status""",
                (entity_type, *assertion_fields),
            ).fetchall()
            assertion_count = db.execute(
                f"SELECT COUNT(*) FROM source_assertion WHERE entity_type=? AND field_name IN ({marks})",
                (entity_type, *assertion_fields),
            ).fetchone()[0]
            asserted_entities = {
                row[0] for row in db.execute(
                    f"SELECT DISTINCT entity_id FROM source_assertion WHERE entity_type=? AND field_name IN ({marks})",
                    (entity_type, *assertion_fields),
                )
            }
            asserted_without_value = db.execute(
                f"""SELECT COUNT(DISTINCT sa.entity_id) FROM source_assertion sa
                    WHERE sa.entity_type=? AND sa.field_name IN ({marks})
                      AND NOT EXISTS (
                        SELECT 1 FROM {table} WHERE {table}.id=sa.entity_id AND ({predicate})
                      )""",
                (entity_type, *assertion_fields),
            ).fetchone()[0]
            populated_with_assertion = db.execute(
                f"""SELECT COUNT(*) FROM {table}
                    WHERE ({predicate}) AND EXISTS (
                      SELECT 1 FROM source_assertion sa
                      WHERE sa.entity_type=? AND sa.entity_id={table}.id
                        AND sa.field_name IN ({marks})
                    )""",
                (entity_type, *assertion_fields),
            ).fetchone()[0]
            by_source = {row[0]: row[1] for row in source_rows}
            by_status = {row[0]: row[1] for row in status_rows}
        else:
            assertion_count = 0
            asserted_entities = set()
            populated_with_assertion = 0
            asserted_without_value = 0
            by_source = {}
            by_status = {}
        report[field] = {
            "entityType": entity_type,
            "totalEntities": total,
            "populatedEntities": populated,
            "missingEntities": total - populated,
            "coveragePercent": round(populated / total * 100, 1) if total else 0.0,
            "assertedEntities": len(asserted_entities),
            "populatedWithoutFieldAssertion": max(0, populated - populated_with_assertion),
            "assertedButNotPopulated": asserted_without_value,
            "assertionCount": assertion_count,
            "assertionsBySource": dict(sorted(by_source.items())),
            "assertionsByStatus": dict(sorted(by_status.items())),
            "preferredSources": source_priority(field),
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="src/recordings.json")
    parser.add_argument("--output", default="metadata-coverage.json")
    parser.add_argument("--db", default=None, help="Optional SQLite catalog for field-level source assertion coverage")
    args = parser.parse_args()
    records = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = audit(records)
    if args.db:
        with sqlite3.connect(args.db) as db:
            report["fieldSourceCoverage"] = audit_database(db)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(f"Audited {report['recordings']} recordings; largest gaps:")
    for item in report["largestGaps"][:6]:
        print(f"  {item['field']}: {item['missing']} missing ({item['coveragePercent']}% covered)")


if __name__ == "__main__":
    main()
