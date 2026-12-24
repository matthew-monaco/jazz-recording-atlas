# Running the full MusicBrainz snapshot ingestion

The complete snapshot cannot safely run on a standard GitHub-hosted runner: the compressed JSON archives alone are about 25 GB, and extraction plus SQLite indexes and intermediate review files require substantially more room. The workflow requires at least **400 GiB free** on the persistent volume; the downloader also checks its own minimum free-space threshold before extraction. a persistent volume around **400 GiB or larger** is the practical target.

## Automated run on a large-disk runner

A workflow is provided at **Actions → MusicBrainz full snapshot ingestion (large-disk runner)**. It is intentionally restricted to a self-hosted Linux x64 runner with the label `musicbrainz-large-disk`. That runner must have:

- at least 400 GiB of free persistent storage mounted at `/mnt/jazz-recording-atlas`;
- `curl`, `tar`, `xz`, and `zstd`;
- network access to the official MusicBrainz dataset host;
- Python 3.12 and enough memory/CPU to build disk-backed SQLite indexes.

The workflow downloads and verifies the JSON archives, stages the canonical CSVs, performs full-stream preflight, runs the resumable album-first pipeline, and saves a small run summary as a GitHub Actions artifact. Bulk source data and SQLite work files remain on the persistent runner volume and are never committed or uploaded as a huge artifact.

The runner is an execution environment, not a data source. It must be registered with this repository or organization and online before the ingestion job can start. No paid hosted runner or cloud resource is provisioned by this repository.

## Automatic refresh schedule

The downloader discovers the current JSON snapshot from the official `LATEST` marker and the newest canonical snapshot from the official canonical-data index; snapshot dates are recorded separately because the two feeds update on different schedules. A scheduler dispatches the ingestion workflow every Wednesday and Saturday at 20:00 UTC. The full-data job targets the persistent `musicbrainz-large-disk` runner; if that runner is offline, GitHub holds the job until a matching runner becomes available. The workflow is concurrency-protected so scheduled runs do not execute in parallel. After a successful refresh, obsolete extracted snapshots are removed to preserve disk space. Once the persistent runner has been registered and remains available, refreshes proceed without a manual workflow click.

## Manual command-line equivalent

From the repository root on the large-disk machine:

```bash
python scripts/download_musicbrainz_snapshots.py --root /mnt/jazz-recording-atlas/data/raw/musicbrainz
python scripts/run_musicbrainz_snapshot_pipeline.py --root /mnt/jazz-recording-atlas/data/raw/musicbrainz
```

The pipeline writes:
- `preflight-report.json`: exact input paths, SHA-256 values, row counts, and stream checks;
- `work/ingestion-manifest.json`: stage hashes and output provenance;
- `work/album-families-tracklist-audited.jsonl`: album-family review data;
- `run-summary.json`: compact completion summary.

The output is a review build, not a published catalog. It preserves release groups and source MBIDs, distinguishes original programme tracks from later bonus tracks only where the source data supports that distinction, and does not infer personnel, composers, life dates, or completeness from missing records.
