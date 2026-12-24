# MusicBrainz low-disk curated catalog ingestion

The global MusicBrainz JSON/canonical dump pipeline remains the authoritative full-database route and still requires the large persistent volume. This alternative does not claim to replace the global dump.

It starts from the repository's curated album-pipeline batch manifests and fetches only the pinned MusicBrainz release records. Each response includes release media/tracklists, artist credits, labels, release group, and requested recording/work/artist/instrument relationships.

## Why this fits ordinary GitHub-hosted runners

- No multi-gigabyte snapshot archives are downloaded or extracted.
- Each response is written atomically to data/musicbrainz-catalog/releases/<release-mbid>.json.
- The manifest records seed provenance, response SHA-256, track counts, fetch state, and fetch timestamp.
- Requests are serialized at 1.1 seconds or more to respect MusicBrainz Web Service rate limiting.
- Existing valid response files are reused, so interrupted runs resume without re-fetching completed releases.
- The workflow commits fetched JSON into GitHub and uploads the compact manifest as an artifact.

## Run

The workflow .github/workflows/musicbrainz-catalog-api-ingestion.yml runs on pushes to its own code/configuration and can also be manually dispatched. Input limit=0 fetches all unique release IDs from the curated batch manifests; a positive limit is useful for a small pilot.

The API subset is not a full MusicBrainz database snapshot. It covers only release IDs already curated by this project. Original-pressing assertions remain claims from the seed manifests and are not proven merely by fetching a MusicBrainz release record. The global snapshot workflow remains available for future full-database ingestion.
