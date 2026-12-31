#!/usr/bin/env python3
"""Build a human-readable duplicate review preview from the clean-rebuild catalogue.

This adapts the existing take-aware pairwise matcher. It never merges recordings.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.audit_duplicate_candidates import candidate_pairs, key


def date_claim(value: str | None) -> dict:
    value = str(value or "").strip()
    return {"value": value} if value and value.casefold() not in {"not found yet", "unknown"} else {}


def adapt_recording(record: dict) -> dict:
    duration_ms = record.get("durationMs")
    identifiers = [
        {"namespace": "musicbrainz-recording", "value": record["id"]}
    ] if record.get("id") else []
    identifiers.extend(
        {"namespace": "isrc", "value": value}
        for value in record.get("isrcs", []) if value
    )
    return {
        "id": record.get("id"),
        "title": record.get("title") or "",
        "disambiguation": record.get("variantLabel") or "",
        "durationSeconds": duration_ms / 1000 if isinstance(duration_ms, (int, float)) else None,
        "recordingDate": date_claim(record.get("recordingDate")),
        "earliestReleaseDate": date_claim(record.get("earliestReleaseYear")),
        "artistCredits": [
            {"name": item.get("name", ""), "entityType": item.get("entity_type")}
            for item in record.get("artistCredits", [])
        ],
        "externalIdentifiers": identifiers,
    }


def appearance_index(record: dict) -> dict[str, dict]:
    result = {}
    for item in record.get("releaseAppearances", []):
        release_id = item.get("releaseId")
        if release_id:
            result[release_id] = item
    return result


def member_summary(record: dict) -> dict:
    appearances = record.get("releaseAppearances", [])
    return {
        "id": record.get("id"),
        "title": record.get("title"),
        "artist": record.get("artist"),
        "durationMs": record.get("durationMs"),
        "recordingDate": record.get("recordingDate") or "not found yet",
        "earliestReleaseYear": record.get("earliestReleaseYear") or "not found yet",
        "artistCredits": [item.get("name") for item in record.get("artistCredits", []) if item.get("name")],
        "releaseAppearanceCount": len(appearances),
    }


def build_preview(catalog: dict) -> dict:
    recordings = catalog.get("recordings", [])
    by_id = {item.get("id"): item for item in recordings if item.get("id")}
    adapted = [adapt_recording(item) for item in recordings]
    pairs = candidate_pairs(adapted)
    reviewed = []

    for pair in pairs:
        left_id, right_id = pair["recordingIds"]
        left, right = by_id[left_id], by_id[right_id]
        left_appearances, right_appearances = appearance_index(left), appearance_index(right)
        shared_ids = sorted(set(left_appearances) & set(right_appearances))
        shared_appearances = []
        for release_id in shared_ids:
            a, b = left_appearances[release_id], right_appearances[release_id]
            shared_appearances.append({
                "releaseId": release_id,
                "title": a.get("title") or b.get("title") or "Untitled release",
                "date": a.get("date") or b.get("date") or "date unknown",
                "leftPosition": (
                    f'Disc {a.get("discNumber")} · Track {a.get("trackNumber")}'
                    if a.get("discNumber") and a.get("trackNumber")
                    else f'Track {a.get("trackNumber")}' if a.get("trackNumber") else None
                ),
                "rightPosition": (
                    f'Disc {b.get("discNumber")} · Track {b.get("trackNumber")}'
                    if b.get("discNumber") and b.get("trackNumber")
                    else f'Track {b.get("trackNumber")}' if b.get("trackNumber") else None
                ),
            })

        evidence = list(pair.get("evidence", []))
        if shared_ids:
            evidence.append("same_release_ids")
        exact_positions = sum(
            1 for release_id in shared_ids
            if left_appearances[release_id].get("trackNumber")
            and left_appearances[release_id].get("trackNumber") == right_appearances[release_id].get("trackNumber")
            and left_appearances[release_id].get("discNumber") == right_appearances[release_id].get("discNumber")
        )
        if exact_positions:
            evidence.append("same_release_track_position")

        # The public preview is always review-only, even when the underlying
        # matcher identifies strong corroboration. No identity is changed here.
        classification = (
            "shared_release_appearance_candidate" if shared_ids
            else pair.get("classification", "review_candidate")
        )
        reviewed.append({
            "id": "::".join(pair["recordingIds"]),
            "title": left.get("title") or right.get("title"),
            "classification": classification,
            "confidence": "strong review candidate" if shared_ids else "review candidate",
            "mergeEligible": False,
            "durationDifferenceSeconds": pair.get("durationDifferenceSeconds"),
            "titleSimilarity": pair.get("titleSimilarity"),
            "artistSimilarity": pair.get("artistSimilarity"),
            "sharedArtists": pair.get("sharedArtists", []),
            "evidence": list(dict.fromkeys(evidence)),
            "sharedReleaseCount": len(shared_ids),
            "sameTrackPositionCount": exact_positions,
            "members": [member_summary(left), member_summary(right)],
            "sharedAppearances": shared_appearances,
        })

    reviewed.sort(key=lambda item: (-item["sharedReleaseCount"], item["title"] or "", item["id"]))
    return {
        "schemaVersion": 1,
        "catalogGeneratedAt": catalog.get("generatedAt"),
        "scope": {
            "albums": len(catalog.get("albums", [])),
            "recordings": len(recordings),
            "source": "data/rebuild/published/catalog.json",
        },
        "candidatePairCount": len(reviewed),
        "candidateRecordingCount": len({member["id"] for pair in reviewed for member in pair["members"]}),
        "automaticMergesPerformed": 0,
        "policy": "Pairwise candidates only. Shared title, artist, duration, identifiers, or release appearances are evidence to inspect, not permission to merge. Alternate takes and explicit performance distinctions remain separate. Every proposed identity decision stays reversible.",
        "limitations": "This preview uses the currently committed clean-rebuild catalogue only. It does not claim that the MusicBrainz or Discogs dumps on the external drive have been ingested.",
        "pairs": reviewed,
    }


def main() -> None:
    source = ROOT / "data/rebuild/published/catalog.json"
    output = ROOT / "src/reconciliation-preview.json"
    catalog = json.loads(source.read_text(encoding="utf-8"))
    report = build_preview(catalog)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f'Built {output.relative_to(ROOT)}: {report["candidatePairCount"]} pair candidates '
        f'across {report["candidateRecordingCount"]} recordings; '
        "0 merges performed."
    )


if __name__ == "__main__":
    main()
