# MusicBrainz bulk-ingestion redesign

## Goal

Build a new release/release-group-first ingestion path. The review unit is an album/release family with editions and nested release tracks. Recordings, works, artists, labels, instruments, and relationships retain independent identities and source provenance. Existing repositories are study material only; this path has separate acquisition, staging, matching, validation, and promotion rules.

## The three datasets

### Full PostgreSQL dump: relational reference

The core PostgreSQL dump includes release groups, releases, media, tracks, recordings, artists/artist credits, works, instruments, labels, and relationship/link tables. Release groups represent abstract albums/singles/EPs; releases are actual editions. Use this as the relational reconciliation source and to recover joins omitted or awkward in document dumps.

Download into isolated staging storage, verify signatures/checksums, record dump timestamp, schema sequence and replication sequence, and import into a temporary PostgreSQL mirror. Export only normalized tables needed by the Atlas. Do not commit dumps or a database to Git, and keep core CC0 data separate from supplementary datasets with different licensing.

### JSON entity dumps: streaming entity ingestion

Start with release JSONL. Each release carries its release-group link, artist credit, media, ordered tracks, recording objects, lengths, and available relationships. Stream line-by-line; never load multi-GB files into memory. Add release-group, recording, work, artist, instrument, label and place entity dumps as separate indexed inputs.

Important documented limits: the standalone recording dump contains only recordings not already embedded in releases; release-contained recordings are found under releases. Work-to-release/recording links must be read from work entities. Some relationships for very large releases are omitted from release documents. Therefore release JSON alone is not a complete relationship graph.

### Canonical dataset: cross-version matching hints

Use canonical_release_redirect.csv to map release MBIDs to a suggested canonical release and release-group MBID. Use canonical_recording_redirect.csv to map recording MBIDs to suggested canonical recordings and canonical releases. canonical_musicbrainz_data.csv is a search/index helper, not a replacement for source entities.

Canonical IDs are not guaranteed stable across snapshots. Store snapshot timestamps and mapping versions. Preserve original MBIDs; never collapse alternate takes, remixes, live performances, or edits just because a canonical redirect exists. Canonical mappings are candidate equivalence hints for navigation and review, never destructive merges or proof of original issue.

## Pipeline

1. Acquire files with source URL, filename, size, SHA-256, signature result, download timestamp, MusicBrainz TIMESTAMP, schema sequence and replication sequence.
2. Stage raw JSONL and retain raw entity records or content-addressed references.
3. Normalize release-group, release, medium, release-track, recording, work, artist, label, instrument and relationship entities, keyed by original MBIDs.
4. Load canonical redirects into separate versioned crosswalk tables.
5. Reconcile JSON-derived entities against PostgreSQL-derived exports by MBID; differences become diagnostics/assertions, never silent overwrites.
6. Group editions by explicit release-group MBID. Missing group IDs remain ungrouped. Never group by title/artist strings alone.
7. Traverse recording↔work and artist↔instrument/performer relationships in both directions. Keep work credits, recording personnel and release artist credits separate.
8. Emit one album-level review record with editions, nested tracklists, missing fields, conflicts, canonical suggestions and provenance.
9. Publish only when the original programme, edition membership and every required track field have been independently verified. Any incomplete/conflicting track blocks the album.

## Semantic safeguards

- Release group = conceptual grouping; release = issue; medium = disc; track = edition-specific ordered appearance; recording = performance; work = composition.
- Preserve disc/track positions, printed number, track title, medium format, medium-reported count, and linked recording MBID independently.
- Compare medium-reported track count to observed track rows. Numbering gaps are diagnostics, not proof of omitted tracks.
- Edition date is not original release year. Keep date precision, territory, status, label/catalogue, barcode and source.
- Recording artist credit is not a performer roster. Only explicit recording-level performer relationships support personnel; instruments require explicit attributes or separate evidence.
- Work relationships may support composer/lyricist roles after checking direction/type. Unknown lyricist status is not equivalent to instrumental.
- Canonical recording mapping is not proof of performance identity. Keep alternate takes distinct absent adjudication.
- MusicBrainz is a structured evidence source, not infallible jazz sessionography or proof of earliest historical release.

## First implementation slice

scripts/ingest_musicbrainz_release_dumps.py now streams release JSONL into album-first JSONL bundles, nests media/tracks, loads canonical release and recording maps, and optionally attaches a PostgreSQL release-export crosscheck. It preserves MBIDs and does not auto-merge or mark candidates complete.

It does not yet import a full PostgreSQL archive itself or claim complete relationship coverage. Next steps: add entity JSONL loaders; versioned PostgreSQL export SQL for release groups/releases/media/tracks/recordings/work links/artist relationships/instruments; deterministic parity reports; then integrate staged assertions into Atlas's existing source_assertion and merge_decision model after dry-run review.

## Run

    python scripts/ingest_musicbrainz_release_dumps.py       --release-jsonl /path/to/mbdump/release       --canonical-release-csv /path/to/canonical_release_redirect.csv       --canonical-recording-csv /path/to/canonical_recording_redirect.csv       --output data/staging/musicbrainz-release-review.jsonl

Optional PostgreSQL release export columns: release_mbid,title,release_group_mbid,date,country,track_count. Raw dumps, mirrors and generated staging files are not committed.
