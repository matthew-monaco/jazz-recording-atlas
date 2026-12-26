#!/usr/bin/env python3
"""Compare jazz snapshot candidates with the live API collector by exact MBID."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def compare_candidates(live_manifest_path: Path, shadow_families_path: Path) -> dict[str, Any]:
    manifest = json.loads(live_manifest_path.read_text(encoding="utf-8"))
    live_groups = {
        str(item.get("release_group_mbid"))
        for item in manifest.get("releases", [])
        if item.get("release_group_mbid")
    }
    shadow_groups: set[str] = set()
    shadow_releases = 0
    with shadow_families_path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                family = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{shadow_families_path}:{line_no}: {error}") from error
            mbid = family.get("release_group_mbid")
            if mbid:
                shadow_groups.add(str(mbid))
            shadow_releases += sum(len(family.get("editions") or []) for _ in [0])
    overlap = live_groups & shadow_groups
    shadow_only = sorted(shadow_groups - live_groups)
    live_only = sorted(live_groups - shadow_groups)
    return {
        "status": "completed_exact_id_comparison",
        "live_manifest": str(live_manifest_path),
        "live_manifest_fetched_at": manifest.get("fetched_at"),
        "live_unique_release_groups": len(live_groups),
        "shadow_unique_release_groups": len(shadow_groups),
        "shadow_release_editions": shadow_releases,
        "overlap_release_groups": len(overlap),
        "shadow_only_release_groups": len(shadow_only),
        "live_only_release_groups": len(live_only),
        "shadow_overlap_rate": round(len(overlap) / len(shadow_groups), 6) if shadow_groups else None,
        "shadow_only_mbid_sample": shadow_only[:100],
        "live_only_mbid_sample": live_only[:100],
        "comparison_policy": "exact_release_group_mbid_only_no_fuzzy_matching",
        "publication": "disabled",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-manifest", type=Path, required=True)
    parser.add_argument("--shadow-families", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare_candidates(args.live_manifest, args.shadow_families)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
