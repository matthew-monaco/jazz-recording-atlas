# MusicBrainz low-disk catalog ingestion

The global MusicBrainz JSON/canonical dump pipeline remains the authoritative full-database route and still requires the large persistent volume. This free alternative uses ordinary GitHub-hosted runners and fetches only selected release records through the public MusicBrainz Web Service.

## Daily automated cycle

The workflow `.github/workflows/musicbrainz-catalog-api-ingestion.yml` runs daily at 01:15 UTC, on relevant pipeline-code changes, and by manual dispatch.

1. Search MusicBrainz for album release groups carrying the community `jazz` tag.
2. Inspect up to 25 previously unseen release groups per run and select the earliest dated official release returned by each group lookup.
3. Append those releases to `data/musicbrainz-catalog/discovery-queue.json` with explicit `unreviewed` status and discovery provenance. A tag is a lead, not a verified genre classification; the selected release is not automatically asserted to be the first pressing.
4. Fetch full release JSON for the curated seeds and discovered candidates. Completed valid responses are reused on later runs.
5. Normalize the saved responses into `album-families.jsonl`, preserving every release edition and its tracklist. Track-specific instrument relationships, work/composer/lyricist links, recording identifiers, and source checksums remain attached to the relevant track.
6. Commit the queue, raw JSON, manifest, and normalized album-family dataset to GitHub.

## Data layout

- `releases/<release-mbid>.json`: original MusicBrainz API response.
- `manifest.json`: release IDs, seed provenance, checksums, fetch state, and observed/expected track counts.
- `discovery-queue.json`: incremental jazz-tagged album leads, all marked unreviewed.
- `discovery-state.json`: search cursor and last-run statistics.
- `album-families.jsonl`: normalized album families, editions, tracklists, and track-specific relationship evidence.

## Safeguards and limitations

- No multi-gigabyte snapshot archives are downloaded or extracted.
- Requests are serialized at 1.1 seconds or more to respect MusicBrainz Web Service rate limits.
- Raw response files are written atomically and checked before reuse.
- Release editions remain distinct; family grouping uses exact MusicBrainz release-group IDs only.
- Personnel is attached only when a recording-level instrument relationship names the performer. No session roster is copied across tracks.
- Missing MusicBrainz lyricist links are labeled `not_recorded_in_musicbrainz`, not treated as proof that no lyricist exists.
- The discovery queue is candidate research material, not publication-ready jazz classification or verified original-pressing evidence. No candidate is automatically published.
- This is a growing curated subset, not a complete MusicBrainz database dump. Search ranking/tag coverage is incomplete and may include false positives.
