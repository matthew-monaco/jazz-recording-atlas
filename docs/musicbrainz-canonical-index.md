# Canonical MusicBrainz index

The canonical datasets are representative-resolution hints, not authority for original release chronology or exact performance identity. This builder streams the large metadata CSV and both redirect CSVs into a local SQLite index with bounded memory.

It accepts plain CSV, .zst (requires zstd CLI), or .xz (requires xz CLI). It records SHA-256 digests and bulk-loads staging tables before replacing active tables in one transaction. The resulting SQLite file is local staging data and must not be committed.

Run:

    python scripts/build_musicbrainz_canonical_index.py \
      --metadata canonical_musicbrainz_data.csv.zst \
      --release-map canonical_release_redirect.csv.zst \
      --recording-map canonical_recording_redirect.csv.zst \
      --database data/staging/musicbrainz-canonical.sqlite

Tables:
- canonical_metadata: representative artist/release/recording names, IDs, combined lookup and score.
- canonical_release_redirect: source release -> representative release + release-group.
- canonical_recording_redirect: source recording -> representative recording + representative release.

Original MBIDs remain the primary identifiers. Canonical redirects are stored separately and may change between snapshots. Do not merge alternate takes, remixes, live recordings or editions solely because of these mappings.
