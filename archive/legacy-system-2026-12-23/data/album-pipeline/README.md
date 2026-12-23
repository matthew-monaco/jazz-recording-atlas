# Continuous album pipeline

The workflow `.github/workflows/album-pipeline.yml` processes the next four-album manifest in `queue.json`.

## Operation

- The workflow is manually dispatchable and scheduled every 30 minutes.
- Queue updates trigger a run; after each batch, the workflow reads the latest `main` queue and immediately dispatches the next batch if one remains.
- A batch publishes atomically only after the required metadata and Spotify gates pass for every track.
- Failed batches are not partially published. The queue pointer advances, a failure JSON is written under `failures/`, a 90-day run artifact preserves logs/database/cache/reports, and the next batch is dispatched.
- Pushes for publication and failure bookmarks retry fetch/rebase/push to tolerate concurrent queue edits.
- The archive and the separate manual full-catalog refresh workflow are not part of this pipeline.

## Files

- `queue.json`: ordered batch queue. Append only complete, curated manifests.
- `state.json`: `next_batch_index`, completed batches, and failed/skipped batches.
- `batch-*.json`: four pinned album programs, original-edition metadata, tracklists, and Spotify album IDs.
- `failures/*.json`: durable run-level bookmarks with run URLs and failed stage outcomes.

## Debugging and retrying a failed batch

1. Open the `run_url` in the failure bookmark and download the matching `album-pipeline-<batch>-<run>` artifact (retained for 90 days).
2. Inspect the metadata report, Spotify match report/cache, and SQLite working database to identify the blocking album or recording.
3. Correct the source manifest or ingestion/matching code. Do not edit the published catalogue or archive to work around an incomplete batch.
4. To retry, create a new batch manifest with a new batch ID and append it to `queue.json`. Do not decrement `next_batch_index` or overwrite the original failure record.
5. The normal queue trigger starts the retry; it still has to pass all publication gates.

A failed batch is deliberately skipped rather than blocking later curated batches. A corrected retry is a new queue entry, so the original failure remains auditable.
