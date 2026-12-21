#!/usr/bin/env python3
"""Import curated, source-backed relationships between original albums and later editions."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EDITION_TYPES = {"original", "reissue", "remaster", "expanded", "anniversary", "compilation", "other"}
REVIEW_STATUSES = {"verified", "candidate", "disputed"}
TRACKLIST_STATUSES = {"verified", "candidate", "incomplete", "disputed"}


def validate_family(family: dict[str, Any]) -> None:
    required = ("id", "title", "original_release_id", "members")
    missing = [key for key in required if not family.get(key)]
    if missing:
        raise ValueError(f"release family is missing required fields: {', '.join(missing)}")
    status = family.get("review_status", "candidate")
    tracklist_status = family.get("original_tracklist_status", "candidate")
    if status not in REVIEW_STATUSES:
        raise ValueError(f"invalid family review_status: {status}")
    if tracklist_status not in TRACKLIST_STATUSES:
        raise ValueError(f"invalid original_tracklist_status: {tracklist_status}")
    members = family["members"]
    if not isinstance(members, list) or not members:
        raise ValueError("release family must contain at least its original release member")
    member_ids = [member.get("release_id") for member in members]
    if len(member_ids) != len(set(member_ids)):
        raise ValueError("release family contains duplicate release_id members")
    original = [member for member in members if member.get("release_id") == family["original_release_id"]]
    if len(original) != 1 or original[0].get("edition_type", "reissue") != "original":
        raise ValueError("family must contain its exact original_release_id as one edition_type='original' member")
    for member in members:
        edition_type = member.get("edition_type", "reissue")
        member_status = member.get("review_status", "candidate")
        member_tracklist_status = member.get("tracklist_status", "candidate")
        if member_tracklist_status not in TRACKLIST_STATUSES:
            raise ValueError(f"invalid tracklist_status for {member.get('release_id')}: {member_tracklist_status}")
        if edition_type not in EDITION_TYPES:
            raise ValueError(f"invalid edition_type for {member.get('release_id')}: {edition_type}")
        if member_status not in REVIEW_STATUSES:
            raise ValueError(f"invalid member review_status for {member.get('release_id')}: {member_status}")
        if member_status == "verified" and member_tracklist_status != "verified":
            raise ValueError(f"verified release membership requires tracklist_status='verified': {member.get('release_id')}")
        if member_status == "verified" and not all(member.get(key) for key in ("source_id", "source_url", "source_locator")):
            raise ValueError(f"verified release membership requires source_id, source_url, and source_locator: {member.get('release_id')}")
    if tracklist_status == "verified" and (
        original[0].get("review_status", "candidate") != "verified"
        or original[0].get("tracklist_status", "candidate") != "verified"
    ):
        raise ValueError("a verified original tracklist requires verified original-release membership and tracklist")
    if status == "verified" and tracklist_status != "verified":
        raise ValueError("a verified release family requires original_tracklist_status='verified'")


def import_release_families(db: sqlite3.Connection, payload: dict[str, Any]) -> tuple[int, int]:
    families = payload.get("families")
    if not isinstance(families, list):
        raise ValueError("manifest must contain a 'families' array")
    family_count = member_count = 0
    for family in families:
        validate_family(family)
        original = db.execute("SELECT 1 FROM release WHERE id=?", (family["original_release_id"],)).fetchone()
        if not original:
            raise ValueError(f"unknown original release_id: {family['original_release_id']}")
        for member in family["members"]:
            if not db.execute("SELECT 1 FROM release WHERE id=?", (member["release_id"],)).fetchone():
                raise ValueError(f"unknown member release_id: {member['release_id']}")
            source_id = member.get("source_id")
            if source_id and not db.execute("SELECT 1 FROM source WHERE id=?", (source_id,)).fetchone():
                raise ValueError(f"unknown source_id {source_id} for release {member['release_id']}")
        db.execute(
            """INSERT INTO release_family
               (id,title,original_release_id,review_status,original_tracklist_status,notes)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET title=excluded.title,
                 original_release_id=excluded.original_release_id,
                 review_status=excluded.review_status,
                 original_tracklist_status=excluded.original_tracklist_status,
                 notes=excluded.notes""",
            (family["id"], family["title"], family["original_release_id"],
             family.get("review_status", "candidate"),
             family.get("original_tracklist_status", "candidate"), family.get("notes")),
        )
        family_count += 1
        for member in family["members"]:
            db.execute(
                """INSERT INTO release_family_member
                   (family_id,release_id,edition_type,review_status,tracklist_status,source_id,source_url,source_locator,notes)
                   VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(family_id,release_id) DO UPDATE SET
                     edition_type=excluded.edition_type,review_status=excluded.review_status,
                     tracklist_status=excluded.tracklist_status,
                     source_id=excluded.source_id,source_url=excluded.source_url,
                     source_locator=excluded.source_locator,notes=excluded.notes""",
                (family["id"], member["release_id"], member.get("edition_type", "reissue"),
                 member.get("review_status", "candidate"), member.get("tracklist_status", "candidate"),
                 member.get("source_id"), member.get("source_url"), member.get("source_locator"), member.get("notes")),
            )
            member_count += 1
    db.commit()
    return family_count, member_count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    payload = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    with sqlite3.connect(args.db) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        families, members = import_release_families(db, payload)
    print(f"Imported {families} release families and {members} release memberships.")


if __name__ == "__main__":
    main()
