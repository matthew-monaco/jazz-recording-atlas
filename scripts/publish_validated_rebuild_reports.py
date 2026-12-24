#!/usr/bin/env python3
"""Promote only complete, independently sourced rebuild reports to the public Atlas."""
from __future__ import annotations
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from scripts.export_rebuild_catalog import build_catalog, validate_report
from scripts.validate_rebuild_album import validate as validate_rebuild_album

REQUIRED_TRACK_SOURCES = {"title", "artist", "primary_release_title", "earliest_release_year", "duration_ms", "composer", "lyricist", "personnel"}

def publication_blockers(report: dict) -> list[str]:
    blockers = []
    album = report.get("album") or {}
    release = report.get("original_release") or {}
    pressing = album.get("original_release") or {}
    if report.get("publication_ready") is not True:
        blockers.append("Research report is not marked publication_ready.")
    blockers.extend(validate_rebuild_album(report))
    blockers.extend(validate_report(report))
    for field in ("id", "title", "date", "release_group_id"):
        if not str(release.get(field) or "").strip():
            blockers.append(f"Original release is missing {field}.")
    for field in ("release_year", "country", "label", "catalog_number", "format"):
        if not str(pressing.get(field) or "").strip():
            blockers.append(f"Original pressing evidence is missing {field}.")
    urls = [str(url) for url in (album.get("source_urls") or []) if str(url).startswith("https://")]
    hosts = {urlparse(url).netloc.casefold() for url in urls}
    if not any(host == "musicbrainz.org" or host.endswith(".musicbrainz.org") for host in hosts):
        blockers.append("No MusicBrainz release/release-group source is recorded.")
    if not any("musicbrainz.org" not in host for host in hosts):
        blockers.append("No independent label, artist, or archival source corroborates the original pressing.")
    for index, track in enumerate(report.get("tracks") or [], 1):
        prefix = f"Track {index} ({track.get('title') or 'untitled'})"
        fields = {str(item.get("field") or "") for item in (track.get("sources") or []) if isinstance(item, dict)}
        missing = set(REQUIRED_TRACK_SOURCES - fields)
        no_lyricist_statuses = {"instrumental", "no_lyrics", "no_lyricist", "not_applicable", "confirmed_none"}
        if (
            "lyricist" in missing
            and not track.get("lyricist")
            and str(track.get("lyricist_status") or "").casefold() in no_lyricist_statuses
            and album.get("lyricist_status_source_url")
        ):
            missing.remove("lyricist")
        if missing:
            blockers.append(f"{prefix}: missing field-level source evidence for {', '.join(sorted(missing))}.")
        for role in ("composer", "lyricist", "personnel"):
            people = track.get(role) or []
            if isinstance(people, dict):
                people = [people]
            for person in people:
                if not isinstance(person, dict):
                    continue
                name = str(person.get("name") or "").strip().casefold()
                has_id = any(person.get(key) for key in ("mbid", "wikidata_id", "musicbrainz_artist_id"))
                if name not in {"traditional", "anonymous"} and not has_id:
                    blockers.append(f"{prefix}: {role} identity for {person.get('name')} lacks an authority ID.")
    return list(dict.fromkeys(blockers))

def promote(research_dir: Path, site_catalog_path: Path, archive_catalog_path: Path, audit_path: Path) -> dict:
    existing = json.loads(site_catalog_path.read_text(encoding="utf-8")) if site_catalog_path.exists() else {"schemaVersion": 1, "albums": [], "recordings": []}
    existing_ids = {str(item.get("id")) for item in existing.get("albums", [])}
    eligible, decisions = [], []
    for path in sorted(research_dir.glob("*.json")):
        if path.name.startswith("."):
            continue
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            blockers = publication_blockers(report)
            album_id = str((report.get("album") or {}).get("id") or path.stem)
            if blockers:
                decisions.append({"album_id": album_id, "report": str(path), "status": "held_for_review", "blockers": blockers})
            elif album_id in existing_ids:
                decisions.append({"album_id": album_id, "report": str(path), "status": "already_published", "blockers": []})
            else:
                eligible.append(report)
                decisions.append({"album_id": album_id, "report": str(path), "status": "approved_for_publication", "blockers": []})
                existing_ids.add(album_id)
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            decisions.append({"album_id": path.stem, "report": str(path), "status": "held_for_review", "blockers": [f"Could not safely read report: {type(exc).__name__}: {exc}"]})
    if eligible:
        catalog = build_catalog(eligible, existing)
        payload = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
        site_catalog_path.parent.mkdir(parents=True, exist_ok=True)
        archive_catalog_path.parent.mkdir(parents=True, exist_ok=True)
        site_catalog_path.write_text(payload, encoding="utf-8")
        archive_catalog_path.write_text(payload, encoding="utf-8")
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "policy": "Only publication_ready reports passing the strict album validator, export validator, original pressing evidence, field-level track sourcing, and authority-ID checks are published. Incomplete candidates remain staged.",
        "reports_reviewed": len(decisions),
        "new_albums_published": len(eligible),
        "decisions": decisions,
    }
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "reports_reviewed": len(decisions),
        "new_albums_published": len(eligible),
        "held_for_review": sum(x["status"] == "held_for_review" for x in decisions),
        "already_published": sum(x["status"] == "already_published" for x in decisions),
    }, indent=2))
    return result

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research-dir", type=Path, default=Path("data/rebuild/research"))
    parser.add_argument("--site-catalog", type=Path, default=Path("src/atlas-catalog.json"))
    parser.add_argument("--archive-catalog", type=Path, default=Path("data/rebuild/published/catalog.json"))
    parser.add_argument("--audit", type=Path, default=Path("data/rebuild/publication-gate.json"))
    args = parser.parse_args()
    promote(args.research_dir, args.site_catalog, args.archive_catalog, args.audit)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
