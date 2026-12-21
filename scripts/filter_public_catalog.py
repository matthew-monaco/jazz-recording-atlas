#!/usr/bin/env python3
"""Create a fail-closed, verified-only catalogue for the public Pages artifact.

The research/refresh workspace may contain candidates. This script is run only
in the deployment workspace and rewrites the committed shards to contain
verified recordings exclusively. It refuses to deploy an empty verified set.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.split_site_catalog import (
    DEFAULT_MANIFEST,
    DEFAULT_MAX_BYTES,
    DEFAULT_OUTPUT_DIR,
    encode_records,
    load_shards,
    shard_paths,
    split_records,
    write_manifest,
)


def verified_records(records: list[dict]) -> list[dict]:
    return [record for record in records if record.get("reviewStatus") == "verified"]


def write_verified_catalog(output_dir: Path, manifest: Path, max_bytes: int = DEFAULT_MAX_BYTES) -> tuple[int, int]:
    records = load_shards(output_dir)
    verified = verified_records(records)
    if not verified:
        raise ValueError("No verified recordings are available; refusing to publish an empty or unreviewed catalogue.")
    shards = split_records(verified, max_bytes=max_bytes)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, shard in enumerate(shards):
        path = output_dir / f"recordings-{index:03d}.json"
        path.write_bytes(encode_records(shard))
        paths.append(path)
    keep = {path.name for path in paths}
    for stale in shard_paths(output_dir):
        if stale.name not in keep:
            stale.unlink()
    write_manifest(paths, manifest, len(verified))
    return len(verified), len(records) - len(verified)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    args = parser.parse_args()
    verified, excluded = write_verified_catalog(args.output_dir, args.manifest, args.max_bytes)
    print(f"Public catalogue: {verified} verified recordings; excluded {excluded} unverified records.")


if __name__ == "__main__":
    main()
