# Catalog refresh and source-ingestion history

> **Status of this document:** a structured research note assembled on 2026-12-26 from the preceding ChatGPT/GitHub investigation in this conversation and a read of the repository's current `main` README, repository file guide, large-disk runbook, and recent commit list. Historical run details below are **conversation-reported** unless explicitly marked as rechecked against current repository files. This is not a replacement for raw Actions logs, artifacts, source snapshots, or the legacy archive.

## Executive summary

The repository has moved beyond the earlier broad refresh design. The current `main` README says a clean rebuild is in progress, that the previous catalog, research batches, caches, scripts, and workflows are being preserved under `archive/legacy-system-2026-12-23/`, and that the new album-first research workspace lives under `data/rebuild/`. The README describes a 236-recording public pilot across 38 original-album programmes and 41 verified release appearances; the original 37,170-record catalogue is said to be preserved under `archive/catalog-pre-pilot/`.

This means historical counts from the old broad refresh (notably 38,450 recordings) must **not** be compared directly with the current 236-recording pilot without reconciling dataset scope, snapshot date, and inclusion rules. The 38,450 figure belongs to a prior audit described in this conversation, not the current public pilot count.

The latest repository commit visible during this documentation pass was `583daac48cf1f986d86df290652bf644fd757a46` (2026-12-26 18:07:40 UTC), titled “Prepare isolated local runner for MusicBrainz shadow ingestion (#242)”. Nearby commits include a MusicBrainz catalog cycle 16 ingestion commit and Wikipedia album-metadata additions. The repository's current architecture therefore includes an album-first rebuild and isolated shadow ingestion, not simply the paused legacy full-refresh workflow.

## Timeline

| Date (UTC) | Event | Evidence / confidence |
|---|---|---|
| 2026-12-23 | Legacy broad catalog refresh run #76 reportedly executed. | Conversation-reported; [Actions run #76](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51231889941). |
| 2026-12-23 | Run #76 reportedly completed Wikidata enrichment, Spotify matching attempt, metadata coverage audit, and duplicate-review artifact upload; catalog commit failed on rebase conflicts and its Pages deployment was skipped. | Conversation-reported from prior log inspection; recheck exact job-step conclusions against the Actions log before operational use. |
| 2026-12-23 | Duplicate review reportedly emitted 12,470 candidate pairs across 10,310 recordings; no merges were performed. | Conversation-reported; artifact link below. |
| 2026-12-24 | Curated ingestion runs reportedly processed roughly 380–381 releases and failed at a publication gate with `ModuleNotFoundError: No module named 'scripts'`; MusicBrainz HTTP 503s were also reported. | Conversation-reported; [run #19](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51654122758), [manifest artifact](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51654122758/artifacts/17795427819). |
| 2026-12-25 | PR #240 reportedly addressed module invocation using `python -m scripts.publish_validated_rebuild_reports`; all four checks reportedly passed, but the PR was not merged at that time. | Conversation-reported; [PR #240](https://github.com/matthew-monaco/jazz-recording-atlas/pull/240). Current PR state was not rechecked in this documentation pass. |
| 2026-12-26 | Earlier status update reported a full snapshot run queued for a self-hosted `musicbrainz-large-disk` runner and a local shadow download cancelled partway through. | Conversation-reported; [snapshot run #3](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/52023372230), [shadow run #3](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51988070631). These run statuses need a fresh Actions check before being treated as current. |
| 2026-12-26 17:40–18:07 UTC | Recent `main` commits include Wikipedia metadata for Al Cohn and Miles Davis albums, MusicBrainz catalog cycle 16, and local-runner preparation for shadow ingestion. | Rechecked via GitHub commit search during this pass. Latest listed commit: [583daac](https://github.com/matthew-monaco/jazz-recording-atlas/commit/583daac48cf1f986d86df290652bf644fd757a46). |

## Legacy refresh: reported step outcomes

The prior investigation described the following results for [run #76](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51231889941). These are retained as historical observations, not assertions about the current rebuild:

| Stage | Reported outcome | Important qualification |
|---|---|---|
| Discogs | Workflow step completed, but source retrieval reportedly returned HTTP 403. | Step success did not mean Discogs records were imported. |
| Wikidata | Enrichment completed; prior update reported 4,298 people matched and 2,088 missing life-date fields filled. | Counts need verification against the original log/artifact. |
| Spotify | Matching ran but hit a development-mode quota limit; one prior update reported 600 of a 1,000-record batch processed, 139 automatic matches, and 395 review candidates. | Not a completed matching queue. Preserve the ISRC-first strategy; do not infer full coverage. |
| Metadata coverage | Audit completed over a reported 38,450 recordings. | This is an old audit scope, not the current public pilot. |
| Duplicate review | Artifact reportedly published with 12,470 candidate pairs across 10,310 recordings. | Review-only; no automatic merges. |
| Catalog commit | Failed during rebase due to conflicts in `src/catalog-shards/recordings-000.json` and `src/data.ts`. | Historical publication failure. |
| Pages deployment | Skipped in the legacy refresh. | A separate Pages deployment later succeeded, but did not publish the failed legacy refresh result. |

Historical duplicate-review artifact: [catalog-review-reports for run #76](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51231889941/artifacts/17630165758).

## Subsequent curated-ingestion issue and proposed fix

The previous investigation reported that curated MusicBrainz ingestion reached a publication gate and failed because Python could not import the `scripts` package when the script was invoked directly. PR #240 changed the invocation to module form. Four checks were reported as passing on 2026-12-25; its merge state and later workflow impact were not checked while creating this dossier.

Related references:
- [PR #240](https://github.com/matthew-monaco/jazz-recording-atlas/pull/240)
- [Curated ingestion run #19](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51654122758)
- [Run #19 manifest artifact](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51654122758/artifacts/17795427819)

## Current repository model (rechecked 2026-12-26)

The current README on `main` says:
- The legacy system is preserved under `archive/legacy-system-2026-12-23/`.
- The new album-first research workspace is under `data/rebuild/`.
- The live catalog is held unchanged while the new engine is tested.
- No new track is published until the whole album passes required-field validation and expanded-edition tracks are accounted for.
- The current public pilot contains 236 distinct recordings, 38 original-album programmes, and 41 verified release appearances.
- The original 37,170-record pre-pilot catalog is preserved under `archive/catalog-pre-pilot/`.
- Every currently published pilot recording has a verified, unique Spotify track ID.
- MusicBrainz recording artist credits are candidates, not verified session personnel; do not promote them to track-level credits without separate evidence and review.

The current [large-disk runbook](musicbrainz-large-disk-run.md) documents a self-hosted Linux x64 runner labelled `musicbrainz-large-disk`, with at least 400 GiB free persistent storage mounted at `/mnt/jazz-recording-atlas`. It says the full snapshot workflow downloads and verifies JSON archives, stages canonical CSVs, performs preflight, runs a resumable album-first pipeline, and emits a compact run summary. The output is a review build, not a published catalog.

## Metrics ledger and scope rules

| Metric | Value | Dataset / scope | Status |
|---|---:|---|---|
| Legacy refresh audit recordings | 38,450 | Run #76 legacy refresh | Conversation-reported; historical |
| Legacy duplicate candidate pairs | 12,470 | Run #76 duplicate review | Conversation-reported; historical |
| Legacy recordings represented in duplicate review | 10,310 | Run #76 duplicate review | Conversation-reported; historical |
| Current public pilot recordings | 236 | Current README on main | Rechecked 2026-12-26 |
| Current public pilot original-album programmes | 38 | Current README on main | Rechecked 2026-12-26 |
| Current public pilot verified release appearances | 41 | Current README on main | Rechecked 2026-12-26 |
| Preserved pre-pilot catalog | 37,170 | `archive/catalog-pre-pilot/` per README | Rechecked as README statement; underlying archive not inspected here |

**Comparison rule:** do not calculate growth, losses, or field-coverage deltas between 38,450 and 236. They refer to different pipeline generations and likely different inclusion criteria. A valid comparison requires a common snapshot date, entity definition, deduplication policy, and denominator.

## Safety and evidence policy

1. Preserve all original exports, logs, manifests, caches, and source snapshots; work from copies or versioned rebuild outputs.
2. Keep source provenance, identifiers, revision/date precision, and match confidence with every imported assertion.
3. Treat MusicBrainz recording artist credits and all fuzzy/ambiguous matches as candidates, not verified session personnel.
4. Keep Spotify ambiguous matches in review; do not promote candidate credits or uncertain matches automatically.
5. Duplicate candidate reports are for human review. Only explicitly confirmed decisions may be applied through the dedicated confirmed-merge process.
6. Never force-push over catalog history, resolve generated-data conflicts by blindly choosing one side, or overwrite the legacy archive.
7. Do not publish a rebuild until its required-field, identity, release-edition, expanded-track, regression, and provenance gates pass.

## Open questions for the next evidence pass

- What is the current state of PR #240, and did a later curated run pass the publication gate?
- What is the current state of full snapshot workflow runs and the self-hosted runner?
- Has the Discogs import retry been reintroduced into the current album-first pipeline, or is it intentionally outside the current rebuild scope?
- Are Wikidata enrichment, ISRC-first Spotify matching, metadata coverage audit, duplicate review, and Pages deployment present in the new pipeline? Verify exact workflow steps before saying they started.
- What is the current rebuild manifest's release-group, release, track, recording, and field-coverage counts?
- Can the old 38,450-record audit be reconstructed from preserved artifacts, and can a scope-aligned baseline be generated for the new pipeline?

## Primary links

- [Repository README](../README.md)
- [Repository file guide](repository-file-guide.md)
- [MusicBrainz large-disk runbook](musicbrainz-large-disk-run.md)
- [Legacy refresh run #76](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51231889941)
- [Legacy duplicate-review artifact](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51231889941/artifacts/17630165758)
- [PR #240](https://github.com/matthew-monaco/jazz-recording-atlas/pull/240)
- [Curated ingestion run #19](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51654122758)
- [Snapshot run #3](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/52023372230)
- [Shadow ingestion run #3](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51988070631)
- [Latest commit at documentation pass](https://github.com/matthew-monaco/jazz-recording-atlas/commit/583daac48cf1f986d86df290652bf644fd757a46)
