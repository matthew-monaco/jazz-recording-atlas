# Missing-metadata queue

The pilot build is deliberately split into a fast first pass and a bounded
follow-up research queue.

## Field rules

- **Duration** is required for every recording.
- **Composer credit** is required for every recording. Credits are structured
  with the role `composer`; a title-only work link does not satisfy this rule.
- **Personnel** is important and queued when absent or not verified, but does
  not make the recording incomplete by itself.
- **Lyricist** is conditional. It is queued only when a source explicitly marks
  `lyricistExpected` or `hasLyrics`; instrumental tracks are not penalized.
- **Recording date** is desirable and queued separately, but is not a required
  completion field.

Candidate credits remain visible but are queued for verification.

## Search discipline

`scripts/missing_metadata.py` consumes the exported recordings and emits
`artifacts/missing-metadata-queue.json`. Each track/field is independent and
carries the next untried sources from `metadata_source_policy.py`. A field
already complete and verified is not queued. Prior source attempts are carried
forward when `--previous-state` is supplied.

The pilot defaults to a 15-second budget per field and 45 seconds per track.
The `SearchBudget` helper exposes monotonic deadlines to source adapters.
Timeouts are recorded as deferred work, not as evidence that a value does not
exist. The queue is suitable for later batch processing across many recordings.

This first implementation builds and tests the selective queue and its budget
contract. It does not yet execute secondary-source searches; those adapters
must consume only queued field/source pairs and persist their attempt outcomes.
