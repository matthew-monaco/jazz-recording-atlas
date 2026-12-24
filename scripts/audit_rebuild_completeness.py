#!/usr/bin/env python3
"""Audit album reports by the exact number of missing publication requirements.

The audit is read-only: it never edits research reports or admits an album to the
site. Spotify IDs and recording dates are deliberately not publication requirements.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


NO_LYRICIST = {"instrumental", "no_lyrics", "no_lyricist", "not_applicable", "confirmed_none"}
EXEMPT_NAMES = {"traditional", "anonymous"}


def _people(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return []
    return [x for x in value if isinstance(x, dict)]


def _has_dates(person: dict[str, Any]) -> bool:
    return bool(person.get("life_dates") or (
        person.get("birth_year") and (person.get("death_year") or person.get("is_living"))
    ))


def missing_requirements(report: dict[str, Any]) -> list[dict[str, str]]:
    album = report.get("album") or {}
    missing: list[dict[str, str]] = []

    def add(field: str, track: str = "", person: str = "") -> None:
        missing.append({"field": field, "track": track, "person": person})

    if not str(album.get("artist") or "").strip():
        add("album_artist")
    if not str(album.get("title") or "").strip():
        add("album_title")

    tracks = report.get("tracks") or []
    if not tracks:
        add("album_tracks")
    for index, track in enumerate(tracks, 1):
        title = str(track.get("title") or f"Track {index}")
        if not str(track.get("artist") or "").strip():
            add("track_artist", title)
        if not str(track.get("primary_release_title") or "").strip():
            add("primary_release_title", title)
        if not str(track.get("earliest_release_year") or "").strip():
            add("earliest_release_year", title)
        try:
            duration_ok = int(track.get("duration_ms") or 0) > 0
        except (TypeError, ValueError):
            duration_ok = False
        if not duration_ok:
            add("duration", title)

        composer = _people(track.get("composer"))
        if not composer and not (
            str(track.get("variant") or "").casefold() == "spoken introduction"
            and track.get("composer_status") == "not_a_composition"
            and track.get("composer_note")
        ):
            add("composer", title)

        lyricists = _people(track.get("lyricist"))
        if not lyricists and str(track.get("lyricist_status") or "").casefold() not in NO_LYRICIST:
            add("lyricist_status", title)

        personnel = _people(track.get("personnel"))
        variant = str(track.get("variant") or "").casefold()
        explicitly_uncredited = bool(
            track.get("is_bonus")
            and track.get("personnel_status") == "not_separately_credited"
            and (variant in {"alternate take", "undubbed version", "breakdown", "false start"}
                 or variant.startswith(("take ", "vocal overdub")))
        )
        if not personnel and not explicitly_uncredited:
            add("personnel", title)

        for role, people in (("composer", composer), ("lyricist", lyricists), ("personnel", personnel)):
            for person in people:
                name = str(person.get("name") or "").strip()
                if name.casefold() not in EXEMPT_NAMES and not _has_dates(person):
                    add(f"{role}_life_dates", title, name or "(unnamed person)")
                if role == "personnel" and not (person.get("instruments") or person.get("instrument")):
                    add("personnel_instrument", title, name or "(unnamed person)")
    return missing


def audit_reports(paths: list[Path]) -> dict[str, Any]:
    albums = []
    tiers: Counter[int] = Counter()
    field_counts: Counter[str] = Counter()
    for path in sorted(paths):
        report = json.loads(path.read_text(encoding="utf-8"))
        missing = missing_requirements(report)
        count = len(missing)
        tiers[count] += 1
        field_counts.update(item["field"] for item in missing)
        album = report.get("album") or {}
        albums.append({
            "id": album.get("id") or path.stem,
            "title": album.get("title") or path.stem,
            "artist": album.get("artist") or "",
            "missing_requirement_count": count,
            "publishable_by_metadata": count == 0,
            "missing": missing,
        })
    return {
        "reports": len(albums),
        "tiers": {str(k): tiers[k] for k in sorted(tiers)},
        "missing_field_counts": dict(sorted(field_counts.items())),
        "albums": albums,
        "policy": "Whole albums only. Spotify ID and recording date are optional; lyricist absence must be explicitly confirmed.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default="data/rebuild/research")
    parser.add_argument("--output", default="data/rebuild/completeness-audit.json")
    args = parser.parse_args()
    directory = Path(args.directory)
    paths = [p for p in directory.glob("*.json") if p.is_file()]
    result = audit_reports(paths)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "albums"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
