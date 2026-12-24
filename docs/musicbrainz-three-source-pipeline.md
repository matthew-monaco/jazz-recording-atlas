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

## Resumability and snapshot safety

The orchestrator keeps `stage-cache.json` in the work directory. Each stage is keyed by SHA-256 fingerprints of its inputs and SHA-256 fingerprints of its outputs. An unchanged stage is reused only when every expected output still exists and its content hash matches. A changed input, missing output, or modified output forces that stage to rebuild; downstream stages then rebuild because their input fingerprints changed.

The entity graph importer builds replacement tables separately and swaps them into place only after every supplied entity dump has been read successfully. This removes stale entities and relationships from the prior snapshot instead of silently accumulating records across dump dates. The swap is transactional. Release and entity JSONL readers support plain text, gzip, xz and zstd inputs (xz/zstd require their command-line decompressors).

The cache is a performance optimization, not a source of truth. Keep each work directory associated with one explicit snapshot set; preserve the source dump files and the generated ingestion manifest. To force a complete rebuild, remove `stage-cache.json` (the derived databases and output files can also be removed). Never mix entity files from different dump dates in one invocation.

## Album-family review output

The intermediate family artifact is `album-families-review.jsonl`; the orchestrator's final review artifact is `album-families-tracklist-audited.jsonl`: one JSON object per exact MusicBrainz release-group ID. Each family contains its release editions, with the original disc and track structures retained inside each edition. A release without a release-group ID remains a singleton family keyed by its release MBID. Title/artist similarity is not used to merge families.

The optional PostgreSQL parity audit remains at the release-edition level, before family assembly, so each edition can be reconciled independently. The family output then nests those audited edition records. A canonical representative release is exposed only as a candidate when all editions agree on one candidate ID; it is never used to replace edition IDs or collapse tracklists.

## Preflight before a full snapshot run

Before starting the expensive index and relationship imports, run the input validator against the exact files you intend to ingest:

    python scripts/validate_musicbrainz_dump_inputs.py \
      --snapshot-label musicbrainz-2026-12-24 \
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
      --report data/staging/musicbrainz-preflight.json

The validator checks file presence/non-emptiness, required CSV headers, duplicate or missing entity types, JSONL samples, full compressed-stream readability, and SHA-256 fingerprints. It records row counts and input provenance in a preflight report. It does not claim to prove that independently downloaded files share one upstream snapshot; retain the upstream download timestamps/metadata alongside the report. Run the orchestrator only after preflight reports `ready_for_ingestion`.

## Tracklist diagnostics

The final `album-families-tracklist-audited.jsonl` adds edition-by-edition diagnostics. For every medium it compares MusicBrainz's reported track count with the number of supplied track records and checks missing, duplicate, and out-of-range numeric positions. Unknown expected counts and absent media are explicit statuses.

A consistent count and position sequence is only a source-data consistency signal. It is not proof that a historical original pressing's tracklist is correct, nor that the album is complete for publication. The output therefore always retains `requires_human_historical_tracklist_verification`; it never marks an album publishable based on numbering alone. Tracklist diagnostics do not merge bonus tracks into the original edition.

To bind the expensive run to that exact validated file set, pass the generated report to the orchestrator:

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
      --snapshot-label musicbrainz-2026-12-24 \
      --preflight-report data/staging/musicbrainz-preflight.json \
      --work-dir data/staging/musicbrainz-2026-12-24

When a preflight report is supplied, the orchestrator checks the complete source-name set and every SHA-256 value before starting. A changed file, omitted source, added source, or mismatched snapshot label stops the run before any ingestion stage begins.
