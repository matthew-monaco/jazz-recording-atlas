# Conversation capture: catalog refresh investigation (2026-12-26)

> This is a preservation copy of the key findings stated in the preceding assistant updates in this ChatGPT conversation. It is **not** a raw export from GitHub Actions. Where a prior update described log inspection, the cited run/artifact is the primary evidence. Preserve this capture as a historical record even if later runs supersede its conclusions.

## Capture metadata

- Repository: [matthew-monaco/jazz-recording-atlas](https://github.com/matthew-monaco/jazz-recording-atlas)
- Capture date: 2026-12-26
- Conversation covered historical activity reported for 2026-12-23 through 2026-12-26.
- Companion synthesis: [catalog-refresh-history.md](catalog-refresh-history.md)
- Current repository README at capture time describes a clean rebuild, a 236-recording public pilot, and preservation of the legacy system and 37,170-record pre-pilot catalog. Those current README statements supersede neither the historic run logs nor this record; they describe a different current scope.

## Preserved findings from the conversation

### Legacy full refresh, run #76 (reported 2026-12-23)

The earlier investigation reported:
- MusicBrainz starter catalog and jazz-tag expansion completed.
- Discogs workflow step completed but the source returned HTTP 403; this was not a successful Discogs import.
- Wikidata enrichment completed; reported 4,298 people matched and 2,088 missing life-date fields filled.
- Spotify matching ran but encountered development-mode quota exhaustion; one update reported 600 of 1,000 intended recordings processed, 139 automatic matches, and 395 review candidates.
- Metadata coverage audit completed for 38,450 recordings.
- Duplicate review completed and published an artifact containing 12,470 candidate pairs across 10,310 recordings.
- No duplicate merges were performed.
- Catalog commit failed while rebasing generated files `src/catalog-shards/recordings-000.json` and `src/data.ts` due to content conflicts.
- Pages deployment from that refresh was skipped.

References:
- [Run #76](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51231889941)
- [Duplicate-review artifact](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51231889941/artifacts/17630165758)

### Curated ingestion and publication-gate issue (reported 2026-12-24)

The earlier investigation reported a curated ingestion of approximately 380–381 releases, with 4,112–4,140 tracks observed and 2 MusicBrainz HTTP 503 failures/skips. Publication failed with `ModuleNotFoundError: No module named 'scripts'`. A manifest artifact was uploaded.

- [Run #19](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51654122758)
- [Manifest artifact](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51654122758/artifacts/17795427819)

### PR #240 (reported 2026-12-25)

The earlier investigation reported PR #240 changed the publication-gate invocation to `python -m scripts.publish_validated_rebuild_reports` and all four checks passed. The earlier update said it remained open and unmerged at that time; current state was not rechecked in this documentation pass.

- [PR #240](https://github.com/matthew-monaco/jazz-recording-atlas/pull/240)

### Full snapshot / shadow-ingestion status (reported 2026-12-26)

The earlier investigation reported:
- A full MusicBrainz snapshot workflow run was queued for a self-hosted runner labelled `musicbrainz-large-disk`; no job steps had started at the time checked.
- A separate local shadow ingestion run began downloading a snapshot but was cancelled during download at approximately 2.5 GB of a 22.1 GB archive; it did not reach validation or ingestion.
- A scheduled dispatcher and watchdog had completed, but neither proves that the large-disk ingestion job began.
- A separate Pages deployment had succeeded, publishing the then-committed site rather than the failed legacy refresh output.

References:
- [Snapshot run #3](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/52023372230)
- [Shadow run #3](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51988070631)
- [Separate Pages deployment run](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51984546302)

## Verbatim-preservation caveat

This file preserves the substance and numerical claims of the prior assistant status reports in an organized form. It is not a byte-for-byte transcript and does not contain raw logs or artifact payloads. Do not cite this file as independent verification of GitHub state; use the linked Actions run, PR, artifact, or commit as the authoritative source.
