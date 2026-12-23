# Resumable album research pipeline v2

## Operating contract

- The workflow's hard job timeout remains 25 minutes; the research step remains bounded at 18 minutes.
- A timeout is an interrupted stage, not a reason to discard work already saved.
- Every recording row is checkpointed after its MusicBrainz metadata and first-pass missing-field audit are written.
- People cache updates are atomically saved during identity enrichment.
- Completed edition-history, secondary-enrichment, person-enrichment and Spotify stages are recorded and reused on a retry.
- Checkpoints are reusable only while the album identity/configuration fingerprint matches the queue entry.
- A checkpoint is research evidence, never a publication signal. Validation and successful Pages deployment remain separate gates.
- The queue stays paused until the pipeline changes are merged, exercised, and explicitly re-armed.

## Stages and data ownership

1. **Release identity / core recordings** — MusicBrainz release metadata and track-level recording identities, credits, dates and provenance. Individual recordings are persisted as they finish. A retry skips recording MBIDs already in the matching checkpoint.
2. **Edition and recording history** — release-group editions, alternate takes, bonus recordings, duplicate candidates and first-appearance evidence. The completed report snapshot is reused after a later-stage failure.
3. **Secondary sources** — Discogs, Wikipedia and configured official session guides. Album-level leads remain leads; they are not silently promoted to track-level credits.
4. **Person enrichment** — musician identity and life dates. The people cache is atomically persisted during lookups so a retry does not repeat already-resolved people.
5. **Spotify matching** — release embeds, album-level batch matching and per-track fallback. A completed matching stage is reused on retry.
6. **Validation and publication** — unchanged strict validation/export gates. A checkpoint or successful research process alone never counts as a published album.

## Reliability controls

- Checkpoint writes use a temporary file, flush + fsync, and atomic replace.
- A SHA-256 fingerprint binds each checkpoint to the queue's album ID, title, artist, MusicBrainz IDs, expected track counts and curated edition/Spotify IDs. Changed inputs invalidate stale work.
- Each checkpoint records current stage, completed stages, report snapshot and update timestamp.
- Stage and recording progress messages include track identity, making long stalls visible in Actions logs.
- Optional Google Custom Search is capped at five 15-second lead queries per album. It is discovery-only and cannot block the core publication gate indefinitely.
- Provider failures remain explicit in report attempts/missing fields. Retries must not silently turn uncertain data into verified credits.

## Recovery order

When the queue is explicitly resumed, failed albums are retried before untouched albums:

1. Mingus Ah Um
2. The Shape of Jazz to Come
3. The Sidewinder
4. A Love Supreme
5. Waltz for Debby

The first three are stored in an explicit retry queue. A successful retry clears that album from the failed set and dispatches the next failed album before untouched work. A retry failure advances to the next failed album; three consecutive recovery failures pause the queue again. A successful publication resets the consecutive-failure counter.

Each retry uses the saved checkpoint if its fingerprint matches. A fresh run is available with `--no-resume`, but should be used only when the checkpoint is corrupt or the album's source configuration has materially changed.
The explicit restart preparation is `python scripts/prepare_rebuild_resume.py --prepare-only` (preview) followed by `python scripts/prepare_rebuild_resume.py` (write state and dispatch). This command is deliberately not run as part of the redesign; the live queue remains paused until acceptance tests pass.

## Rollout / acceptance tests

Before queue restart:

- Run the complete rebuild unit-test suite, including checkpoint tests.
- Exercise checkpoint save/reload, fingerprint invalidation, recording deduplication and completed-stage reuse.
- Run one controlled album with a deliberately interrupted/restarted run and verify that already-checkpointed recordings and completed enrichment stages are not fetched again.
- Confirm that partial reports and checkpoint files survive failed Actions runs.
- Confirm that validation still blocks incomplete metadata and that queue advancement still requires a successful live Pages deployment.
- Only then clear the pause flag and dispatch the first failed album.

## Known diagnostic limitation

Earlier runs did not log a sufficiently granular stage timeline. The Sidewinder log shows intermittent MusicBrainz 503 responses followed by a long period without useful progress output. That does not conclusively identify the blocked call. The new recording/stage progress logs and persisted checkpoints are intended to identify the exact slow stage on the next controlled run.
