#!/usr/bin/env python3
"""Read-only integrity check for the one previously observed MusicBrainz release archive."""
from __future__ import annotations

import json
import lzma
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The existing Linux runner mounts the user's E: volume at /mnt/e.
# This is the sole approved input; no directory discovery is performed.
ARCHIVE = Path(
    "/mnt/e/MusicBrainzShadow/runner-work/jazz-recording-atlas/"
    "_musicbrainz_shadow/data/raw/musicbrainz/archives/release.tar.xz.partial"
)
SUMMARY = ROOT / "artifacts" / "musicbrainz-archive-verification.json"
CHUNK_SIZE = 1024 * 1024
MAX_OUTPUT = 8 * 1024 * 1024


def _tar_header_is_valid(header: bytes) -> bool:
    if len(header) != 512 or not any(header):
        return False
    raw_checksum = header[148:156].strip(b"\\0 ")
    try:
        expected = int(raw_checksum or b"0", 8)
    except ValueError:
        return False
    actual = sum(header[:148]) + (32 * 8) + sum(header[156:])
    return actual == expected


def verify(archive: Path = ARCHIVE, summary_path: Path = SUMMARY) -> dict:
    """Verify XZ stream EOF/checksums and first tar header without writing to E:."""
    resolved = archive.resolve(strict=True)
    if resolved != ARCHIVE.resolve(strict=False):
        raise ValueError(f"Refusing to inspect any file other than the approved archive: {resolved}")
    if not resolved.is_file():
        raise ValueError("Approved MusicBrainz archive is not a regular file")

    before = resolved.stat()
    if before.st_size == 0:
        raise ValueError("Approved MusicBrainz archive is empty")

    decoder = None
    stream_count = 0
    uncompressed_bytes = 0
    first_header = bytearray()
    with resolved.open("rb") as source:
        while True:
            compressed = source.read(CHUNK_SIZE)
            if not compressed:
                break
            pending = compressed
            while pending or (decoder is not None and not decoder.needs_input):
                if decoder is None:
                    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
                output = decoder.decompress(pending, max_length=MAX_OUTPUT)
                pending = decoder.unused_data
                if output:
                    uncompressed_bytes += len(output)
                    if len(first_header) < 512:
                        first_header.extend(output[: 512 - len(first_header)])
                if decoder.eof:
                    stream_count += 1
                    decoder = None
                    if not pending:
                        break
                elif decoder.needs_input:
                    break
                else:
                    pending = b""

    if decoder is not None:
        raise ValueError("XZ stream did not reach its end marker; archive may be incomplete")
    if stream_count < 1:
        raise ValueError("No complete XZ stream was found")
    if not _tar_header_is_valid(bytes(first_header)):
        raise ValueError("XZ data is complete, but the first tar header failed validation")

    after = resolved.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Archive changed while being checked; completion cannot be confirmed")

    result = {
        "status": "verified_complete",
        "path": str(resolved),
        "file_bytes": after.st_size,
        "xz_streams_verified": stream_count,
        "uncompressed_bytes_checked": uncompressed_bytes,
        "tar_first_header_valid": True,
        "file_unchanged_during_check": True,
        "source_modified": False,
        "method": "read-only full XZ decompression/checksum and first tar-header validation",
    }
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(result, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    try:
        verify()
    except (OSError, EOFError, lzma.LZMAError, ValueError) as error:
        print(f"VERIFICATION FAILED: {error}", file=sys.stderr)
        raise SystemExit(1)
