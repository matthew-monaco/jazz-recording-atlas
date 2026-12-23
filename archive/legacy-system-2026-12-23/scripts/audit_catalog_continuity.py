#!/usr/bin/env python3
"""Fail a catalog refresh if it drops previously published metadata.

The comparison runs after the continuity merge and before publication. Existing
recordings may disappear only when the database contains an explicit duplicate
merge decision. Empty fresh values may never erase previously populated fields.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any


def populated(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def lost_paths(old: Any, new: Any, prefix: str = "") -> list[str]:
    """Return paths where a populated old value has become empty or disappeared."""
    if not populated(old):
        return []
    if isinstance(old, dict):
        if not isinstance(new, dict):
            return [prefix or "<root>"]
        lost = []
        for key, value in old.items():
            path = f"{prefix}.{key}" if prefix else key
            if populated(value) and (key not in new or not populated(new[key])):
                lost.append(path)
            elif isinstance(value, (dict, list)) and key in new:
                lost.extend(lost_paths(value, new[key], path))
        return lost
    if isinstance(old, list):
        if not isinstance(new, list):
            return [prefix or "<root>"]
        # The merge contract is additive for lists. Compare serialized entries
        # so order changes do not matter and repeated source evidence is retained.
        new_items = {json.dumps(item, sort_keys=True, ensure_ascii=False) for item in new}
        old_items = {json.dumps(item, sort_keys=True, ensure_ascii=False) for item in old}
        return [] if old_items.issubset(new_items) else [prefix or "<root>"]
    return [] if populated(new) else [prefix or "<root>"]


def audit_continuity(prior: list[dict], current: list[dict], dropped_ids: set[str] | None = None) -> list[str]:
    dropped = dropped_ids or set()
    current_by_id = {item.get("id"): item for item in current if item.get("id")}
    errors = []
    for old in prior:
        recording_id = old.get("id")
        if not recording_id or recording_id in dropped:
            continue
        new = current_by_id.get(recording_id)
        if new is None:
            errors.append(f"{recording_id}: previously published recording disappeared")
            continue
        for path in lost_paths(old, new):
            errors.append(f"{recording_id}: previously populated field was lost: {path}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", required=True)
    parser.add_argument("--current", required=True)
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    prior = json.loads(Path(args.prior).read_text(encoding="utf-8"))
    current = json.loads(Path(args.current).read_text(encoding="utf-8"))
    with sqlite3.connect(args.db) as db:
        dropped = {row[0] for row in db.execute(
            "SELECT merged_id FROM merge_decision WHERE entity_type='recording' AND decision='merged'"
        )}
    errors = audit_continuity(prior, current, dropped)
    if errors:
        print("Catalog continuity audit failed:")
        for error in errors[:100]:
            print(" - " + error)
        raise SystemExit(1)
    print(f"Catalog continuity verified: {len(prior):,} prior recordings checked; {len(dropped):,} explicit duplicate merges allowed.")


if __name__ == "__main__":
    main()
