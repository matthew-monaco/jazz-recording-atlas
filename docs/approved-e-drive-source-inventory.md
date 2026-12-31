# Approved E: source inventory

The local self-hosted runner is allowed to inspect only these two roots:

- `/mnt/e/MusicBrainzShadow`
- `/mnt/e/MusicBrainzDumps`

The inventory workflow performs a **metadata-only** inventory to discover which downloaded source files are present. It records relative filenames, extensions, byte sizes, and modification times. It does not open file contents, calculate hashes, follow symlinks, or inspect any path outside the two roots. It skips common generated/dependency directories and the runner's `runner-work` directory so the checkout and its own outputs are not recursively inventoried.

The runner checkout may itself live on E:. The workflow therefore does not incorrectly reject the runner merely because its workspace is on that drive. The inventory is a discovery artifact, not an ingestion. Each discovered dataset is then mapped to its importer and provenance.

## Known source lanes in the repository

- MusicBrainz: official dumps/snapshots and the separately observed release archive.
- Discogs: the explicitly approved 2026-12-01 Jazz Masters and Jazz Releases XML files.
- Jazz Trio Database (JTD): metadata and annotation archive; use `scripts/ingest_jtd.py`. Keep restricted audio separate from metadata ingestion.
- Dig That Lick / Jazz Encyclopedia: `scripts/ingest_jazz_encyclopedia.py`; the user has confirmed permission for their downloaded sources.
- Jazz Search: documented as a discovery-seed input, not a complete jazz definition.
- Vinyl Standard: the user has confirmed permission for their downloaded sources; assess its actual files and importer rather than retaining a redundant permission gate.

Do not treat the source list above as proof that a local file exists. The inventory artifact establishes actual filenames and sizes. Do not publish raw dumps or restricted audio.
