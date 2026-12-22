#!/usr/bin/env python3
"""Validate a curated album batch without publishing incomplete work metadata.

Track count, durations, verified personnel, and at least one verified composer
credit per track are hard requirements. Any supplied composer credit must be verified.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def has_valid_duration(value: Any) -> bool:
    """Accept only positive integer seconds; reject bools, strings and fractions."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def validate_metadata(manifest: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    expected = int(manifest["expected_track_count"])
    missing = {
        "duration": [row.get("title", "") for row in rows if not has_valid_duration(row.get("durationSeconds"))],
        "verifiedPersonnel": [
            row.get("title", "") for row in rows
            if not any(
                credit.get("creditType") == "performer"
                and credit.get("sourceStatus") == "verified"
                for credit in (row.get("credits") or [])
            )
        ],
        "composer": [
            row.get("title", "") for row in rows
            if not any(
                credit.get("role") == "composer"
                and credit.get("sourceStatus") == "verified"
                for work in (row.get("works") or [])
                for credit in (work.get("credits") or [])
            )
        ],
    }
    unverified_composers = [
        {"track": row.get("title", ""), "composer": credit.get("name", ""),
         "status": credit.get("sourceStatus")}
        for row in rows
        for work in (row.get("works") or [])
        for credit in (work.get("credits") or [])
        if credit.get("role") == "composer" and credit.get("sourceStatus") != "verified"
    ]
    report = {
        "batch": manifest.get("pilot_id"),
        "tracks": len(rows),
        "expectedTracks": expected,
        "durationComplete": expected - len(missing["duration"]),
        "personnelComplete": expected - len(missing["verifiedPersonnel"]),
        "composerCreditsPresent": expected - len(missing["composer"]),
        "composerCreditsMissing": missing["composer"],
        "unverifiedComposerCredits": unverified_composers,
        "missing": {
            "duration": missing["duration"],
            "verifiedPersonnel": missing["verifiedPersonnel"],
            "verifiedComposer": missing["composer"],
        },
        "policy": "Every track requires at least one verified composer credit; any supplied composer credit must be verified.",
    }
    blockers = []
    if len(rows) != expected:
        blockers.append(f"Expected {expected} tracks, got {len(rows)}")
    if missing["duration"]:
        blockers.append("Missing durations: " + ", ".join(missing["duration"]))
    if missing["verifiedPersonnel"]:
        blockers.append("Missing verified personnel: " + ", ".join(missing["verifiedPersonnel"]))
    if missing["composer"]:
        blockers.append("Missing verified composer credits: " + ", ".join(missing["composer"]))
    if unverified_composers:
        blockers.append("Unverified composer credits are present.")
    report["blockers"] = blockers
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--recordings", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    rows = json.loads(Path(args.recordings).read_text(encoding="utf-8"))
    report = validate_metadata(manifest, rows)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["blockers"]:
        raise SystemExit("Required metadata incomplete; batch will be bookmarked and skipped.")


if __name__ == "__main__":
    main()
