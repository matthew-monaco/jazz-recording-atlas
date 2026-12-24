# MusicBrainz JSON entity graph staging

This importer complements release JSON ingestion. It streams entity JSONL files (plain or .xz) for release groups, works, artists, standalone recordings, instruments, labels and other MusicBrainz entity types into a local SQLite staging graph.

It stores each original entity JSON payload keyed by (entity_type, MBID), plus each relationship as a separate assertion with source/target entity types and MBIDs, relationship type, direction, attributes, begin/end dates, ended flag, original relationship JSON, source filename and SHA-256. It never turns a relationship into a composer/personnel fact without later semantic adjudication.

Example:

    python scripts/ingest_musicbrainz_entity_dumps.py \
      --database data/staging/musicbrainz-entities.sqlite \
      --input release-group=/path/mbdump/release-group \
      --input work=/path/mbdump/work \
      --input artist=/path/mbdump/artist \
      --input instrument=/path/mbdump/instrument

Use release JSONL with scripts/ingest_musicbrainz_release_dumps.py for edition-specific nested tracklists. This graph store is for cross-entity enrichment and relationship auditing. The standalone recording dump is supplementary: most recordings attached to releases are embedded in release JSON, so do not treat it as the full recording inventory.

The database is local staging output, not a Git artifact. Re-ingestion is idempotent by entity MBID and relationship source identity, and each source file is fingerprinted.
