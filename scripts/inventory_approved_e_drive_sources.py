#!/usr/bin/env python3
"""Inventory filenames and sizes under the two user-approved E: data roots.

This is a metadata-only discovery pass: it never opens or hashes file contents,
never follows symlinks, and never reads outside the two fixed roots. The local
GitHub Actions runner checkout is excluded to prevent self-inventory.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Iterable

ALLOWED_ROOTS = (
    Path("/mnt/e/MusicBrainzShadow"),
    Path("/mnt/e/MusicBrainzDumps"),
)
SKIP_DIR_NAMES = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", ".cache",
    "runner-work",
}


def inventory_root(root: Path) -> dict:
    root = root.resolve(strict=False)
    if root not in ALLOWED_ROOTS:
        raise ValueError(f"Root is not allow-listed: {root}")
    result = {"root": str(root), "status": "missing", "file_count": 0, "total_bytes": 0, "files": []}
    if not root.is_dir():
        return result

    result["status"] = "inventoried"
    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        dirnames[:] = sorted(
            name for name in dirnames
            if name not in SKIP_DIR_NAMES
            and not (current_path / name).is_symlink()
        )
        for filename in sorted(filenames):
            path = current_path / filename
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat(follow_symlinks=False)
            except OSError as error:
                result["files"].append({
                    "path": path.relative_to(root).as_posix(),
                    "status": "stat_error",
                    "error": type(error).__name__,
                })
                continue
            relative = path.relative_to(root).as_posix()
            result["files"].append({
                "path": relative,
                "size_bytes": stat.st_size,
                "suffix": path.suffix.lower(),
                "modified_unix": int(stat.st_mtime),
            })
            result["file_count"] += 1
            result["total_bytes"] += stat.st_size

    result["files"].sort(key=lambda item: item["path"].casefold())
    return result


def build_inventory(roots: Iterable[Path] = ALLOWED_ROOTS) -> dict:
    return {
        "inventory_type": "metadata_only",
        "content_read": False,
        "checksums_computed": False,
        "symlinks_followed": False,
        "excluded_directory_names": sorted(SKIP_DIR_NAMES),
        "roots": [inventory_root(root) for root in roots],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = build_inventory()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + ".partial")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    for root in report["roots"]:
        print(f'{root["root"]}: {root["status"]}; {root["file_count"]:,} files; {root["total_bytes"]:,} bytes')
    print(f"Metadata-only inventory written to {args.output}")


if __name__ == "__main__":
    main()
