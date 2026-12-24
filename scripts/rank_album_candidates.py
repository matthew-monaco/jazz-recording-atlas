#!/usr/bin/env python3
"""Rank album candidates by distance from Atlas's whole-album publication gate.

Research reports are audited against the strict publication contract. Optional
Spotify IDs and recording dates never affect rank. Bulk MusicBrainz candidates
are accepted as discovery candidates only; their earliest release date remains
a candidate, not a verified original chronology.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from audit_rebuild_completeness import missing_requirements


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def track_coverage(album: dict[str, Any], tracks: list[dict[str, Any]]) -> dict[str, Any]:
    # A known full-edition count is preferred. Original count is only a
    # minimum-coverage check, not proof that later additions have been found.
    total = album.get("expected_total_tracks")
    basis = "expected_total_tracks"
    if total is None:
        total = album.get("expected_original_tracks")
        basis = "expected_original_tracks_minimum"
    try:
        expected = int(total) if total is not None else None
    except (TypeError, ValueError):
        expected = None
    actual = len(tracks)
    if expected is None or expected <= 0:
        return {"track_coverage_status": "unknown", "expected_track_count": None,
                "track_count": actual, "missing_track_count": None, "track_count_basis": None}
    return {"track_coverage_status": ("complete" if basis == "expected_total_tracks" else "minimum_met") if actual >= expected else "incomplete",
            "expected_track_count": expected, "track_count": actual,
            "missing_track_count": max(0, expected - actual), "track_count_basis": basis}


def report_rank(path: Path) -> dict[str, Any]:
    report = load_json(path)
    album = report.get("album") or {}
    tracks = report.get("tracks") or []
    missing = missing_requirements(report)
    coverage = track_coverage(album, tracks)
    # Count every applicable publication slot, including every person's bio
    # dates and every performer's instrument. This makes percentages comparable
    # across albums of different lengths.
    slots = 3  # album artist, album title, non-empty album tracklist
    for track in tracks:
        slots += 7  # artist, release title/year, duration, composer, lyricist status, personnel
        composer = track.get("composer") or []
        lyricist = track.get("lyricist") or []
        personnel = track.get("personnel") or []
        if isinstance(composer, dict): composer = [composer]
        if isinstance(lyricist, dict): lyricist = [lyricist]
        if isinstance(personnel, dict): personnel = [personnel]
        for role, people in (("composer", composer), ("lyricist", lyricist), ("personnel", personnel)):
            for person in people if isinstance(people, list) else []:
                if not isinstance(person, dict):
                    continue
                if str(person.get("name") or "").casefold() not in {"traditional", "anonymous"}:
                    slots += 1  # life dates
                if role == "personnel":
                    slots += 1  # track-specific instrument
    return {
        "id": album.get("id") or path.stem,
        "title": album.get("title") or path.stem,
        "artist": album.get("artist") or "",
        "source_type": "researched_album_report",
        **coverage,
        "missing_requirement_count": len(missing),
        "required_slot_count": slots,
        "completion_percent": round(100 * (slots - len(missing)) / slots, 2) if slots else 0.0,
        "publishable_by_metadata": not missing,
        "missing_field_counts": _field_counts(missing),
        "missing": missing,
        "report_path": str(path),
    }


def _field_counts(missing: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in missing:
        field = str(item.get("field") or "unknown")
        counts[field] = counts.get(field, 0) + 1
    return dict(sorted(counts.items()))


def bulk_rank(path: Path) -> list[dict[str, Any]]:
    payload = load_json(path)
    albums = payload.get("albums", []) if isinstance(payload, dict) else []
    ranked = []
    for album in albums:
        missing = album.get("missing_requirements") or []
        tracks = album.get("tracks") or []
        total_slots = max(len(missing), 3 + 7 * len(tracks))
        coverage = track_coverage(album, tracks)
        ranked.append({
            "id": album.get("id") or album.get("release_group_mbid") or "",
            "title": album.get("title") or "",
            "artist": album.get("artist") or "",
            "source_type": "musicbrainz_bulk_candidate",
            **coverage,
            "missing_requirement_count": len(missing),
            "required_slot_count": total_slots,
            "completion_percent": round(100 * (total_slots - len(missing)) / total_slots, 2) if total_slots else 0.0,
            "publishable_by_metadata": False,
            "missing_field_counts": _field_counts(missing),
            "missing": missing,
            "candidate_original_release_date": album.get("earliest_release_date_candidate") or "",
            "chronology_status": "candidate_only_requires_Atlas_release_family_verification",
        })
    return ranked


def legacy_rank(path: Path) -> list[dict[str, Any]]:
    payload = load_json(path)
    candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
    ranked = []
    for candidate in candidates:
        ranked.append({
            **candidate,
            "source_type": "legacy_musicbrainz_release_candidate",
            "publishable_by_metadata": False,
        })
    return ranked


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports-dir", type=Path, default=Path("data/rebuild/research"))
    parser.add_argument("--bulk-candidates", type=Path)
    parser.add_argument("--legacy-candidates", type=Path)
    parser.add_argument("--queue", type=Path, default=Path("data/rebuild/queue.json"))
    parser.add_argument("--output", type=Path, default=Path("data/rebuild/album-priority-ranking.json"))
    args = parser.parse_args()

    ranked = [report_rank(path) for path in sorted(args.reports_dir.glob("*.json"))]
    if args.bulk_candidates and args.bulk_candidates.exists():
        ranked.extend(bulk_rank(args.bulk_candidates))
    if args.legacy_candidates and args.legacy_candidates.exists():
        ranked.extend(legacy_rank(args.legacy_candidates))
    # Complete track coverage outranks unknown coverage; known short tracklists
    # rank last. Within a coverage tier, metadata gaps determine the priority.
    coverage_order = {"complete": 0, "minimum_met": 1, "unknown": 2, "incomplete": 3}
    ranked.sort(key=lambda x: (
        coverage_order.get(x.get("track_coverage_status", "unknown"), 1),
        x.get("missing_track_count") if x.get("missing_track_count") is not None else 0,
        x["missing_requirement_count"],
        -x["completion_percent"],
        x["title"].casefold(),
        x["id"],
    ))
    queue_items = load_json(args.queue).get("albums", []) if args.queue.exists() else []
    assessed_ids = {item["id"] for item in ranked}
    unassessed = [{
        "id": item.get("id", ""), "title": item.get("title", ""),
        "artist": item.get("artist", ""),
        "status": "unassessed_no_research_report",
        "reason": "No current track-level research report; completeness cannot be scored without evidence.",
    } for item in queue_items if item.get("id") not in assessed_ids]
    tiers: dict[str, int] = {}
    for item in ranked:
        key = str(item["missing_requirement_count"])
        tiers[key] = tiers.get(key, 0) + 1
    result = {
        "schema_version": 1,
        "generated_by": "scripts/rank_album_candidates.py",
        "publication_policy": "Whole album only. Spotify ID and recording date are optional. Lyricist absence must be explicitly confirmed. Composer, performer and applicable lyricist life dates are required. Personnel must be evidenced at track level.",
        "ranking_method": "Verified full track coverage first, then original-program minimum met, then unknown coverage, then known incomplete tracklists (fewest missing tracks first within that group). Within each coverage tier: ascending exact count of missing individual metadata requirements, then descending completion percentage, then deterministic title/id.",
        "candidate_count": len(ranked),
        "candidate_counts_by_source": {source: sum(1 for item in ranked if item.get("source_type") == source) for source in sorted({item.get("source_type", "unknown") for item in ranked})},
        "queue_target_count": len(queue_items),
        "unassessed_queue_target_count": len(unassessed),
        "ranked_album_candidates": ranked,
        "unassessed_queue_targets": unassessed,
        "missing_requirement_tiers": tiers,
        "scope_note": "Research reports, optional bulk MusicBrainz candidates, and optional legacy release candidates present at run time are ranked. Track coverage is complete only when expected_total_tracks is met. Meeting expected_original_tracks alone is minimum_met, not proof of a complete expanded edition. Bulk candidates without a verified expected track count remain coverage-unknown. Queue entries without evidence reports are not assigned speculative completeness scores.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "candidate_count": len(ranked),
        "queue_target_count": len(queue_items),
        "unassessed_queue_target_count": len(unassessed),
        "missing_requirement_tiers": tiers,
        "top_candidates": [
            {k: item[k] for k in ("id", "title", "artist", "track_coverage_status", "expected_track_count", "track_count", "missing_track_count", "missing_requirement_count", "completion_percent")}
            for item in ranked[:10]
        ],
        "output": str(args.output),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
