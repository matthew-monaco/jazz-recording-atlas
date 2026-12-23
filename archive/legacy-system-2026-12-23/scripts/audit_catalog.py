#!/usr/bin/env python3
"""Quality and coverage audit for the exported Jazz Recording Atlas catalog."""
from __future__ import annotations
import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


def title_key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).casefold()
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def audit(records: list[dict]) -> dict:
    if not isinstance(records, list) or not records:
        raise ValueError("Catalog is empty or is not a recording list.")
    if any(not isinstance(record, dict) or not record.get("id") or not record.get("title") for record in records):
        raise ValueError("Every catalog entry must have an id and title.")

    title_groups = defaultdict(list)
    performer_count = composer_count = lyricist_count = 0
    no_performers = no_recording_date = no_release_date = 0
    no_spotify = 0
    artist_ids, composer_ids, lyricist_ids, group_names, sources = set(), set(), set(), set(), Counter()
    review_status = Counter()
    recording_precision = Counter()
    release_precision = Counter()

    for record in records:
        credits = record.get("credits") or []
        works = record.get("works") or []
        performers = [c for c in credits if c.get("creditType") in {"performer", "leader"}]
        performer_count += len(performers)
        if not performers:
            no_performers += 1
        for credit in credits:
            if credit.get("personId"):
                artist_ids.add(credit["personId"])
        for work in works:
            for credit in work.get("credits") or []:
                person_id = credit.get("personId")
                if person_id:
                    artist_ids.add(person_id)
                if credit.get("role") == "composer":
                    composer_count += 1
                    if person_id:
                        composer_ids.add(person_id)
                elif credit.get("role") == "lyricist":
                    lyricist_count += 1
                    if person_id:
                        lyricist_ids.add(person_id)
        for credit in record.get("artistCredits") or []:
            if credit.get("personId"):
                artist_ids.add(credit["personId"])
            if credit.get("entityType") == "group":
                group_names.add(credit.get("name", ""))
        date = record.get("recordingDate") or {}
        release = record.get("earliestReleaseDate") or {}
        recording_precision[date.get("precision") or "unknown"] += 1
        release_precision[release.get("precision") or "unknown"] += 1
        no_recording_date += not bool(date.get("value"))
        no_release_date += not bool(release.get("value"))
        spotify = record.get("spotify") or {}
        no_spotify += spotify.get("status", "pending") == "pending"
        review_status[record.get("reviewStatus", "unknown")] += 1
        for source in record.get("provenance") or []:
            sources[source] += 1
        title_groups[title_key(record["title"])].append(record)

    possible_duplicates = []
    for key, group in title_groups.items():
        if key and len(group) > 1:
            possible_duplicates.append({
                "normalizedTitle": key,
                "count": len(group),
                "recordingIds": [r["id"] for r in group[:10]],
            })
    possible_duplicates.sort(key=lambda item: (-item["count"], item["normalizedTitle"]))

    return {
        "recordings": len(records),
        "uniquePeopleReferenced": len(artist_ids),
        "creditedGroups": len(group_names - {""}),
        "performerCredits": performer_count,
        "recordingsWithoutPerformerCredits": no_performers,
        "composerCredits": composer_count,
        "lyricistCredits": lyricist_count,
        "uniqueComposers": len(composer_ids),
        "uniqueLyricists": len(lyricist_ids),
        "recordingsWithoutRecordingDate": no_recording_date,
        "recordingsWithoutEarliestReleaseDate": no_release_date,
        "recordingDatePrecision": dict(recording_precision),
        "earliestReleaseDatePrecision": dict(release_precision),
        "spotifyPending": no_spotify,
        "reviewStatus": dict(review_status),
        "sourceCoverage": dict(sources),
        "possibleDuplicateTitleGroups": len(possible_duplicates),
        "possibleDuplicateExamples": possible_duplicates[:25],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="src/recordings.json")
    parser.add_argument("--output", help="Optional path for a JSON audit report.")
    args = parser.parse_args()
    records = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = audit(records)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
