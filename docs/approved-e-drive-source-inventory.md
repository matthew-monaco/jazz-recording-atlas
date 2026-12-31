# Approved E: source inventory

The local self-hosted runner is allowed to inspect only these two roots:

- `/mnt/e/MusicBrainzShadow`
- `/mnt/e/MusicBrainzDumps`

The manual workflow `.github/workflows/inventory-approved-e-drive-sources.yml` performs a **metadata-only** inventory to discover which downloaded source files are present. It records relative filenames, extensions, byte sizes, and modification times. It does not open file contents, calculate hashes, follow symlinks, or inspect any path outside the two roots. It skips common generated/dependency directories such as `.git`, `node_modules`, and Python virtual environments.

The inventory is a discovery artifact, not an ingestion. Each discovered dataset must then be mapped to its own importer, stable identifiers, provenance, and reuse terms before its contents are read or imported.

## Known source lanes in the repository

- MusicBrainz: official dumps/snapshots and the separately observed release archive.
- Discogs: the explicitly approved 2026-12-01 Jazz Masters and Jazz Releases XML files.
- Jazz Trio Database (JTD): MIT-licensed annotation/metadata archive; use `scripts/ingest_jtd.py`. Do not import the separately restricted audio.
- Dig That Lick / Jazz Encyclopedia: `scripts/ingest_jazz_encyclopedia.py`; import is blocked until a written reuse-permission reference is supplied.
- Jazz Search: documented as a discovery-seed input, not a complete jazz definition.
- Vinyl Standard: bulk import remains disabled pending explicit reuse permission.

Do not treat the source list above as proof that a local file exists. The inventory artifact establishes actual filenames and sizes; ingestion preflight must then verify exact files and terms. Do not publish raw dumps or restricted audio.
