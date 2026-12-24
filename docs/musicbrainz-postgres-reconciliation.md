# PostgreSQL dump reconciliation

After importing a MusicBrainz PostgreSQL dump in an isolated PostgreSQL instance, run scripts/musicbrainz_postgres_exports.sql to export release and release-track rows. Then stage those exports:

    python scripts/ingest_musicbrainz_postgres_exports.py \
      --release-csv musicbrainz-release-export.csv \
      --track-csv musicbrainz-release-track-export.csv \
      --database data/staging/musicbrainz-postgres.sqlite

Compare JSON-derived album bundles to the independent relational export:

    python scripts/audit_musicbrainz_postgres_parity.py \
      --albums data/staging/musicbrainz-release-review.jsonl \
      --postgres-database data/staging/musicbrainz-postgres.sqlite \
      --output data/staging/musicbrainz-postgres-audited.jsonl

The audit checks release-group identity, title, edition date, disc/track positions, track IDs, recording IDs, titles, durations and observed track counts. Differences are attached as diagnostics; PostgreSQL values never silently overwrite JSON values. A matching crosscheck confirms parity between two representations of MusicBrainz, not historical correctness or publication completeness.
