# MusicBrainz bulk snapshot staging

This stages the official MusicBrainz JSON dump and canonical redirect data for the album-first ingestion pipeline. It deliberately keeps bulk data outside Git.

## Snapshot pair

- JSON dump: `20261223-001001` (23 December 2026)
- Canonical dump: `20261217-080003` (17 December 2026)

These are the latest available directories checked when this procedure was prepared, but they are **not the same snapshot date**. The pipeline manifest records both dates; canonical mappings are best-effort cross-snapshot helpers, not proof of synchronization.

Official sources:
- [MusicBrainz JSON dump documentation](https://musicbrainz.org/doc/Development/JSON_Data_Dumps)
- [Canonical MusicBrainz data documentation](https://musicbrainz.org/doc/Canonical_MusicBrainz_data)
- [JSON snapshot directory](https://ftp.musicbrainz.org/pub/musicbrainz/data/json-dumps/20261223-001001/)
- [Canonical snapshot directory](https://ftp.musicbrainz.org/pub/musicbrainz/canonical_data/musicbrainz-canonical-dump-20261217-080003/)

## Requirements

Use a machine or attached volume with **at least 300 GiB free** as a conservative starting point. More may be needed for SQLite indexes, intermediate JSONL files, and the final review output. For practical headroom, use a volume around 400 GiB or larger. A standard GitHub-hosted runner is not an appropriate target for this full snapshot.

Install `curl`, `tar`, `xz`, and `zstd`, then from the repository root run:

```bash
python scripts/download_musicbrainz_snapshots.py
```

The downloader resumes partial downloads with curl, verifies every JSON archive against the publisher's SHA-256 manifest, extracts only the entity members the current pipeline consumes, extracts the three canonical CSVs, and writes `data/raw/musicbrainz/download-manifest.json`. Re-running it skips already present downloads and extracted files; remove a damaged file to force it to be fetched again.

All archives and extracted files live under `data/raw/musicbrainz/`. Do not commit this directory. The JSON archive checksums are verified against the upstream SHA256SUMS. The canonical archive's SHA-256 is recorded locally; this script does not claim upstream signature verification for that archive.

## Next pipeline step

After staging, use the exact paths recorded in `download-manifest.json` with:

- `scripts/validate_musicbrainz_dump_inputs.py` to produce a preflight report.
- `scripts/run_musicbrainz_dump_ingestion.py` with that report, the four entity inputs, the release JSONL, and a persistent work directory.

Do not publish the resulting album review file automatically. Tracklist audits and human source verification remain required, and no album is publishable merely because its track positions are sequential.
