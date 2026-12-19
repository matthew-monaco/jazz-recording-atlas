#!/usr/bin/env python3
"""Field-level metadata coverage audit for the exported recording catalog."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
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
        "recordingDate": lambda r: (r.get("recordingDate") or {}).get("value"),
        "earliestReleaseDate": lambda r: (r.get("earliestReleaseDate") or {}).get("value"),
        "duration": lambda r: r.get("durationSeconds"),
        "performerCredits": lambda r: [
            c for c in (r.get("credits") or [])
            if c.get("creditType") in {"performer", "leader"}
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

    by_source = Counter()
    for record in records:
        for source in set(record.get("provenance") or []):
            by_source[source] += 1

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
    return {
        "recordings": len(records),
        "fieldCoverage": fields,
        "largestGaps": priorities,
        "sourceRecordCoverage": dict(sorted(by_source.items())),
        "recordingDatePrecision": dict(date_precision),
        "earliestReleaseDatePrecision": dict(release_precision),
        "notes": [
            "Coverage describes fields present in the export, not source reliability.",
            "Source counts indicate record-level provenance only; they do not attribute individual fields to a source.",
            "Release metadata is counted when at least one release appearance supplies the field.",
            "No catalog records are modified by this audit.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="src/recordings.json")
    parser.add_argument("--output", default="metadata-coverage.json")
    args = parser.parse_args()
    records = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = audit(records)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(f"Audited {report['recordings']} recordings; largest gaps:")
    for item in report["largestGaps"][:6]:
        print(f"  {item['field']}: {item['missing']} missing ({item['coveragePercent']}% covered)")


if __name__ == "__main__":
    main()
