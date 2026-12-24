# One-command three-source ingestion

The orchestrator runs the canonical mapping index, JSON release import, JSON entity relationship staging, album enrichment, and optional PostgreSQL parity audit as a reproducible local workflow.

Example after downloading and extracting the current MusicBrainz datasets:

    python scripts/run_musicbrainz_dump_ingestion.py \
      --canonical-metadata /data/canonical_musicbrainz_data.csv.zst \
      --canonical-release-map /data/canonical_release_redirect.csv.zst \
      --canonical-recording-map /data/canonical_recording_redirect.csv.zst \
      --release-jsonl /data/mbdump/release \
      --entity-input release-group=/data/mbdump/release-group \
      --entity-input work=/data/mbdump/work \
      --entity-input artist=/data/mbdump/artist \
      --entity-input instrument=/data/mbdump/instrument \
      --entity-input label=/data/mbdump/label \
      --postgres-release-csv /data/musicbrainz-release-export.csv \
      --postgres-track-csv /data/musicbrainz-release-track-export.csv \
      --work-dir data/staging/musicbrainz-2026-12

All large databases, source dumps, and generated JSONL files remain local under the work directory and must not be committed. The ingestion manifest records source paths and SHA-256 digests plus entity counts and cross-check results. The final output is one JSON object per release/album, with nested media and tracks, canonical representative suggestions, work and personnel relationship claims, and optional independent PostgreSQL parity diagnostics.

The PostgreSQL export CSVs must be generated from an isolated import of the full MusicBrainz PostgreSQL dump using scripts/musicbrainz_postgres_exports.sql. JSON dumps and canonical data alone are useful without PostgreSQL, but the PostgreSQL cross-check is the third independent ingestion layer.
