# Parallel MusicBrainz shadow pipeline

## Purpose

Build a second, bulk-snapshot-based discovery and enrichment lane while the existing curated MusicBrainz API collector continues unchanged. The shadow lane is for candidate discovery, track/release-family coverage, and measurable comparison. It is not a publisher and must not write into the live catalogue.

## Isolation contract

- Do not edit, disable, pause, reschedule, or change concurrency settings for the existing `musicbrainz-catalog-api-ingestion.yml` workflow.
- Do not read-modify-write its discovery state, manifests, release cache, publication gate, or `src/atlas-catalog.json`.
- Use a separate persistent root, e.g. `/mnt/jazz-recording-atlas-shadow/data/raw/musicbrainz`, and a distinct Actions concurrency group.
- Keep all derived files under a shadow-only namespace. No commits to `main`, no public-site deployment, and no publication.
- If the large-disk runner is occupied by another snapshot job, queue the shadow job rather than competing for its disk or CPU.

## Pipeline

1. **Snapshot acquisition** — reuse the existing checksum-verified MusicBrainz JSON and canonical snapshot downloader, but give it the shadow root. Record the JSON and canonical snapshot identifiers, archive checksums, extracted-file checksums, and source URLs.
2. **Preflight** — run the existing input validator. Require the release, release-group, recording, artist, work, and instrument inputs; verify files are non-empty and stream decompression to EOF.
3. **Local graph build** — reuse the existing disk-backed canonical index, release bundle ingestion, entity/relationship graph, enrichment, album-family builder, and tracklist diagnostics. Preserve original MBIDs and source relationships; canonical redirects remain suggestions, never automatic identity merges.
4. **Jazz candidate selection** — add a separate streaming stage over release-group entities and built album families. Initially select exact release groups with an explicit MusicBrainz jazz genre/tag and primary type Album. Retain tag counts and source entity provenance. Do not use fuzzy title/artist matching. Report candidates not selected and the reason. Broaden tag policy only after measuring precision and recall against the existing API-discovered candidate set.
5. **Shadow outputs** — write candidate families, track rows, source/coverage summaries, anomalies, and snapshot manifest only beneath the shadow root. Upload compact summaries and selected review artifacts as Actions artifacts; keep the large raw dumps on the dedicated persistent volume.
6. **Comparison** — compare by release-group MBID and release MBID against the live collector's read-only snapshot. Report new/overlapping candidates, track-count differences, canonical mapping coverage, duplicate IDs, and missing relationships. Never copy shadow output into live files automatically.
7. **Review/enrichment lane** — generate gap queues by field (work/composer/lyricist, track-specific personnel/instruments, life dates, original-edition evidence). Enrichment claims must retain field-level source, URL, locator, observed time, precision, and review status. Human verification remains mandatory for publication.

## Operational model

- Initial execution: manually dispatched, one snapshot at a time.
- Runtime: dedicated large-disk self-hosted runner label; distinct working directory and concurrency group. The current API collector runs on GitHub-hosted runners, so the bulk job does not share its workspace or local state.
- Scheduling: enable a cadence only after the first shadow run proves disk capacity, runtime, and data quality. Avoid scheduling at the same time as the existing full-snapshot job.
- Failure behavior: preserve completed checksum-verified downloads and stage-cache outputs; fail closed on missing inputs, checksum mismatch, incomplete streams, or invalid manifests.
- Publication: permanently disabled in this workflow. Promotion requires a separate, reviewed change and the existing strict publication gate.

## Acceptance criteria for first run

- Existing API collector workflow and its outputs are unchanged.
- Shadow root is disjoint from the existing full-snapshot root.
- Snapshot checksums and all required inputs validate.
- Candidate selection is deterministic and keyed by exact MBIDs.
- No fuzzy merges, no automatic personnel inference, and no publication.
- A report compares shadow candidates with the live candidate set and records coverage, overlap, novelty, anomalies, and runtime.
- The run is reproducible from its snapshot label and input checksums.
