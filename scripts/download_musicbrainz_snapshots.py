#!/usr/bin/env python3
"""Download and stage the official MusicBrainz JSON and canonical snapshots.

Archives and extracted data stay under data/raw/musicbrainz (git-ignored).
Requires curl, tar, xz, zstd, and at least 300 GiB free disk space.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

JSON_INDEX = "https://data.metabrainz.org/pub/musicbrainz/data/json-dumps/"
CANONICAL_INDEX = "https://data.metabrainz.org/pub/musicbrainz/canonical_data/"
JSON_ARCHIVES = {
    "release.tar.xz": "mbdump/release",
    "release-group.tar.xz": "mbdump/release-group",
    "recording.tar.xz": "mbdump/recording",
    "artist.tar.xz": "mbdump/artist",
    "work.tar.xz": "mbdump/work",
    "instrument.tar.xz": "mbdump/instrument",
}
CANONICAL_FILES = {
    "canonical_musicbrainz_data.csv": "canonical_metadata.csv",
    "canonical_release_redirect.csv": "canonical_release_redirect.csv",
    "canonical_recording_redirect.csv": "canonical_recording_redirect.csv",
}
MIN_FREE_BYTES = 300 * 1024**3


def run(command: list[str], *, capture: bool = False) -> str:
    result = subprocess.run(command, check=True, text=True, capture_output=capture)
    return result.stdout if capture else ""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, destination: Path, expected_sha256: str | None = None) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and destination.stat().st_size:
        if expected_sha256 is None or sha256(destination) == expected_sha256:
            print(f"Already downloaded: {destination}")
            return
        print(f"Existing file failed checksum; discarding it: {destination}")
        destination.unlink()
    partial = destination.with_name(destination.name + ".partial")
    if partial.is_file() and partial.stat().st_size and expected_sha256:
        if sha256(partial) == expected_sha256:
            print(f"Completed partial download already matches SHA-256: {partial}")
            partial.replace(destination)
            return
    print(f"Downloading/resuming {url}")
    run(["curl", "--fail", "--location", "--retry", "10", "--retry-all-errors",
         "--continue-at", "-", "--output", str(partial), url])
    if expected_sha256:
        try:
            verify(partial, expected_sha256)
        except RuntimeError:
            # A full-length but corrupt partial cannot be repaired by HTTP range resume.
            # Remove it so the next run starts a clean transfer rather than repeating failure.
            partial.unlink(missing_ok=True)
            raise
    partial.replace(destination)


def discover_latest_snapshots() -> tuple[str, str]:
    """Resolve current upstream snapshots instead of freezing a stale directory name."""
    with urlopen(JSON_INDEX + "LATEST", timeout=60) as response:
        json_snapshot = response.read().decode("ascii").strip()
    if not re.fullmatch(r"\d{8}-\d{6}", json_snapshot):
        raise RuntimeError(f"MusicBrainz JSON LATEST contains an invalid snapshot label: {json_snapshot!r}")

    with urlopen(CANONICAL_INDEX, timeout=60) as response:
        listing = response.read().decode("utf-8", errors="replace")
    canonical_snapshots = re.findall(r"musicbrainz-canonical-dump-(\d{8}-\d{6})/", listing)
    if not canonical_snapshots:
        raise RuntimeError("Could not discover a canonical MusicBrainz snapshot in the official index")
    canonical_snapshot = max(canonical_snapshots)
    return json_snapshot, canonical_snapshot


def load_sha256sums(url: str) -> dict[str, str]:
    with urlopen(url, timeout=60) as response:
        lines = response.read().decode("ascii").splitlines()
    result = {}
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            result[parts[-1].lstrip("*")] = parts[0].lower()
    return result


def verify(path: Path, expected: str) -> None:
    actual = sha256(path)
    if actual != expected:
        raise RuntimeError(f"SHA-256 mismatch for {path.name}: expected {expected}, got {actual}")
    print(f"SHA-256 verified: {path.name}")


def extraction_is_current(destination: Path, archive_sha256: str, member: str) -> bool:
    stamp = destination.with_name(destination.name + ".source.json")
    if not destination.is_file() or not destination.stat().st_size or not stamp.is_file():
        return False
    try:
        metadata = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (
        metadata.get("archive_sha256") == archive_sha256
        and metadata.get("member") == member
        and metadata.get("output_sha256") == sha256(destination)
    )


def write_extraction_stamp(destination: Path, archive_sha256: str, member: str) -> None:
    stamp = destination.with_name(destination.name + ".source.json")
    temporary_stamp = stamp.with_name(stamp.name + ".partial")
    temporary_stamp.write_text(json.dumps({
        "archive_sha256": archive_sha256,
        "member": member,
        "output_sha256": sha256(destination),
    }, indent=2) + "\n", encoding="utf-8")
    temporary_stamp.replace(stamp)


def extract_json(archive: Path, member: str, destination: Path, archive_sha256: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if extraction_is_current(destination, archive_sha256, member):
        print(f"Already extracted and verified: {destination}")
        return
    print(f"Extracting {member}")
    partial = destination.with_name(destination.name + ".partial")
    try:
        with partial.open("wb") as output:
            subprocess.run(["tar", "-xJOf", str(archive), member], check=True, stdout=output)
        if not partial.stat().st_size:
            raise RuntimeError(f"extracted member is empty: {member}")
        partial.replace(destination)
        write_extraction_stamp(destination, archive_sha256, member)
    except Exception:
        partial.unlink(missing_ok=True)
        raise


def extract_canonical(archive: Path, destination: Path, archive_sha256: str) -> dict[str, Path]:
    listing = run(["tar", "--zstd", "-tf", str(archive)], capture=True).splitlines()
    by_name = {}
    for member in listing:
        basename = Path(member).name
        if basename in CANONICAL_FILES:
            by_name[basename] = member
    missing = sorted(set(CANONICAL_FILES) - set(by_name))
    if missing:
        raise RuntimeError(f"Canonical archive is missing expected CSV files: {missing}")
    result = {}
    destination.mkdir(parents=True, exist_ok=True)
    for basename, output_name in CANONICAL_FILES.items():
        member = by_name[basename]
        output = destination / output_name
        if extraction_is_current(output, archive_sha256, member):
            print(f"Already extracted and verified: {output}")
        else:
            print(f"Extracting {member}")
            partial = output.with_name(output.name + ".partial")
            try:
                with partial.open("wb") as stream:
                    subprocess.run(["tar", "--zstd", "-xOf", str(archive), member],
                                   check=True, stdout=stream)
                if not partial.stat().st_size:
                    raise RuntimeError(f"extracted canonical member is empty: {member}")
                partial.replace(output)
                write_extraction_stamp(output, archive_sha256, member)
            except Exception:
                partial.unlink(missing_ok=True)
                raise
        result[basename] = output
    return result

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/raw/musicbrainz"))
    parser.add_argument("--skip-space-check", action="store_true")
    args = parser.parse_args()
    for executable in ("curl", "tar", "xz", "zstd"):
        if not shutil.which(executable):
            parser.error(f"required executable not found: {executable}")
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(root).free
    if not args.skip_space_check and free < MIN_FREE_BYTES:
        parser.error(f"{free / 1024**3:.1f} GiB free; at least 300 GiB is required by this conservative preflight. "
                     "Use a disk with more capacity or explicitly pass --skip-space-check.")
    json_snapshot, canonical_snapshot = discover_latest_snapshots()
    json_base = f"{JSON_INDEX}{json_snapshot}"
    canonical_base = f"{CANONICAL_INDEX}musicbrainz-canonical-dump-{canonical_snapshot}"
    archive_dir = root / "archives"
    json_dir = root / f"json-{json_snapshot}"
    canonical_dir = root / f"canonical-{canonical_snapshot}"
    json_dir.mkdir(parents=True, exist_ok=True)
    canonical_dir.mkdir(parents=True, exist_ok=True)

    sums = load_sha256sums(f"{json_base}/SHA256SUMS")
    for filename, member in JSON_ARCHIVES.items():
        expected = sums.get(filename)
        if not expected:
            raise RuntimeError(f"SHA256SUMS does not contain {filename}")
        archive = archive_dir / filename
        download(f"{json_base}/{filename}", archive, expected)
        extract_json(archive, member, json_dir / member, expected)

    canonical_archive = archive_dir / f"musicbrainz-canonical-dump-{canonical_snapshot}.tar.zst"
    download(f"{canonical_base}/{canonical_archive.name}", canonical_archive)
    canonical_archive_sha256 = sha256(canonical_archive)
    canonical = extract_canonical(canonical_archive, canonical_dir, canonical_archive_sha256)

    manifest = {
        "json_snapshot": json_snapshot,
        "canonical_snapshot": canonical_snapshot,
        "json_base_url": json_base,
        "canonical_base_url": canonical_base,
        "json_archives": {
            name: {"path": str(archive_dir / name), "sha256": sums[name]}
            for name in JSON_ARCHIVES
        },
        "canonical_archive": {"path": str(canonical_archive), "sha256": canonical_archive_sha256},
        "pipeline_inputs": {
            "canonical_metadata": str(canonical["canonical_musicbrainz_data.csv"]),
            "canonical_release_map": str(canonical["canonical_release_redirect.csv"]),
            "canonical_recording_map": str(canonical["canonical_recording_redirect.csv"]),
            "release_jsonl": str(json_dir / "mbdump/release"),
            "entity_inputs": {
                kind: str(json_dir / member)
                for kind, member in (("release-group", "mbdump/release-group"),
                                     ("artist", "mbdump/artist"), ("recording", "mbdump/recording"), ("work", "mbdump/work"),
                                     ("instrument", "mbdump/instrument"))
            },
        },
        "note": "JSON and canonical snapshots are from different publication dates; do not treat them as synchronized.",
    }
    manifest_path = root / "download-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\nStaging complete. Manifest: {manifest_path}")
    print(json.dumps(manifest["pipeline_inputs"], indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
