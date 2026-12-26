#!/usr/bin/env python3
"""Select jazz-tagged album families from a MusicBrainz snapshot without fuzzy matching."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any


def _tag_names(entity: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for field in ("tags", "genres"):
        values = entity.get(field) or []
        if not isinstance(values, list):
            continue
        for value in values:
            if isinstance(value, dict):
                name = value.get("name") or value.get("genre")
            else:
                name = value
            if isinstance(name, str) and name.strip():
                names.add(name.strip().casefold())
    return names


def jazz_album_release_groups(database: Path) -> dict[str, dict[str, Any]]:
    """Return exact release-group MBIDs carrying an explicit jazz tag/genre."""
    con = sqlite3.connect(database)
    try:
        rows = con.execute(
            "SELECT mbid, payload_json FROM mb_entity WHERE entity_type = 'release-group'"
        )
        selected: dict[str, dict[str, Any]] = {}
        for mbid, payload in rows:
            entity = json.loads(payload)
            primary_type = str(entity.get("primary-type") or "").casefold()
            if primary_type != "album":
                continue
            tags = _tag_names(entity)
            if "jazz" not in tags:
                continue
            selected[str(mbid)] = {
                "primary_type": entity.get("primary-type"),
                "matched_tags": sorted(tags & {"jazz"}),
                "source": "MusicBrainz release-group snapshot entity",
                "source_mbid": str(mbid),
                "source_url": f"https://musicbrainz.org/release-group/{mbid}",
            }
        return selected
    finally:
        con.close()


def select_families(entities_db: Path, families_path: Path, output_path: Path) -> dict[str, Any]:
    selected = jazz_album_release_groups(entities_db)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    families_seen = candidates_written = editions_written = tracks_written = 0
    matched_group_ids: set[str] = set()
    with families_path.open(encoding="utf-8") as source, output_path.open("w", encoding="utf-8") as output:
        for line_no, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                family = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{families_path}:{line_no}: {error}") from error
            if not isinstance(family, dict):
                raise ValueError(f"{families_path}:{line_no}: expected JSON object")
            families_seen += 1
            release_group_mbid = str(family.get("release_group_mbid") or "")
            evidence = selected.get(release_group_mbid)
            if not evidence:
                continue
            family["shadow_discovery"] = {
                "status": "candidate",
                "method": "exact_release_group_jazz_tag",
                "evidence": evidence,
                "publication_status": "not_assessed_not_publishable",
            }
            output.write(json.dumps(family, ensure_ascii=False, separators=(",", ":")) + "\n")
            candidates_written += 1
            matched_group_ids.add(release_group_mbid)
            for edition in family.get("editions") or []:
                editions_written += 1
                for medium in edition.get("media") or []:
                    tracks_written += len(medium.get("tracks") or [])
    unmatched_tagged_groups = sorted(set(selected) - matched_group_ids)
    return {
        "status": "completed_shadow_discovery",
        "method": "exact MusicBrainz release-group primary-type Album plus explicit jazz tag/genre",
        "families_examined": families_seen,
        "jazz_tagged_album_release_groups_in_entity_dump": len(selected),
        "candidate_families_written": candidates_written,
        "candidate_editions_written": editions_written,
        "candidate_tracks_written": tracks_written,
        "tagged_release_groups_without_family": len(unmatched_tagged_groups),
        "unmatched_release_group_mbids_sample": unmatched_tagged_groups[:100],
        "output": str(output_path),
        "publication": "disabled_human_verification_required",
        "identity_policy": "exact_MBIDs_only_no_fuzzy_merges_no_automatic_personnel_inference",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entities-db", type=Path, required=True)
    parser.add_argument("--families", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()
    summary = select_families(args.entities_db, args.families, args.output)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
