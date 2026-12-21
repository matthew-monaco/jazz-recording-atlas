# Data directory

This directory contains the Atlas database schema and small, human-maintained source inputs. It is not the public frontend catalog export.

- `schema.sql` is the canonical SQLite schema used by `scripts/init_db.py` and the ingestion pipeline. Changes to tables, indexes, constraints, or provenance relationships belong here and should be covered by tests.
- `brian-discography-seeds.txt` contains targeted BRIAN report identifiers used by the specialist-discography ingestion workflow. Treat entries as curated research targets, not verified credits.
- `wikipedia-album-seeds.txt` contains album-page research targets consumed by the Wikipedia source-discovery and metadata collection scripts. These are leads, not authoritative metadata assertions.
- `spotify-matches.json` is a small persistent match/cache artifact used by Spotify enrichment. Do not treat cached matches as independently verified recording identity.
- The local working database is `data/atlas.sqlite3`, created by `scripts/init_db.py` and populated by the ingestion pipeline. It is generated runtime state and is not committed to GitHub.
- The public-facing catalog is split into four JSON shards under `src/catalog-shards/recordings-*.json`. The shards are generated from the SQLite database by `scripts/export_site.py` and `scripts/split_site_catalog.py`; the frontend loads them through `src/data.ts`.
- For a human-readable overview of the entities and relationships, see `docs/data-model.md` and `data/schema.sql`.

Keep source provenance and reuse/licensing restrictions attached to every new input. Generated files should name their producing script and must not be hand-edited as a substitute for fixing the generator.
