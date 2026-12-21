# Continuous research cycles and release lineage

## Purpose

The Atlas is a continuously expanding, recording-first jazz discography. Album intake is open-ended: operators may submit lists of any size, including successive lists of 1,000 or more albums. Research must preserve all useful work, publish only fully qualified recordings, and improve through short, measured research cycles.

This plan combines two requirements:
- iterative research: begin with approximately 10 albums, evaluate, make targeted improvements, and repeat; increase batch size only when measured reliability supports it;
- release lineage: preserve an album's original programme while documenting later reissues, expanded editions, bonus tracks, alternate takes, and other release appearances without rewriting history.

## 1. Continuous intake and adaptive research

The persistent intake store is the source of truth; a queue is only a scheduling view. Each album intake record should retain submitted title, artist, optional source/list identifier, resolved album/release-group identity and candidate original release(s), deduplication links, current research state, blockers, next action, retry eligibility, evidence references, and research-cycle/playbook versions.

Suggested job states: submitted, identity_resolution, ready, researching, partially_researched, blocked, ready_for_validation, verified, published, duplicate, and deferred. Do not collapse source unavailability, genuine absence, ambiguity, and incomplete work into one failure state.

### Research-cycle policy

1. Start with a cohort of approximately 10 albums selected for expected metadata accessibility and learning value.
2. Research each album using the current versioned playbook.
3. Produce a retrospective with completion rate, field-level coverage, Spotify match quality, source effectiveness, time/cost, manual interventions, and blocker categories.
4. Propose small, evidence-based strategy changes. Record the reason and expected effect for each change.
5. Run regression tests and compare the next cohort against the previous baseline.
6. Repeat. Increase the cohort size (for example 20, 40–50, then 100+) only after multiple successful cycles demonstrate stable quality and operational reliability.

A larger cohort must not remove intermediate checks. At larger sizes, use sub-batches and checkpoints while retaining the same retrospective cadence. A strategy change must not silently relax publication requirements. Preserve playbook versions and experiment outcomes so improvements can be attributed and rolled back.

The research playbook should accumulate proven source routes, query patterns, identity-resolution techniques, Spotify matching rules, known source limitations, and unsuccessful approaches. Previously blocked jobs should be eligible for re-evaluation when relevant source access or methods improve.

## 2. Original album and release lineage

The canonical model distinguishes:
- Album programme / original work of curation: the historically defined original album programme.
- Release edition: a specific physical or digital issue, with its own date, territory, label, catalogue number, format, and track sequence.
- Release-track appearance: a track occupying a position on one specific release edition.
- Recording: one unique captured performance, which can appear on multiple releases.
- Musical work: the composition performed by one or more recordings.

The original release's tracklist is immutable historical evidence. Later editions add release appearances; they do not append tracks to or overwrite the original tracklist.

A release edition should be linked to an album programme only when evidence supports the relationship. Distinguish a straightforward reissue/remaster from an expanded edition, a bonus-track edition, a compilation, a box set, or a related release. A compilation that happens to contain one track from an album must not automatically become an edition of that album.

### Track relationship and display classification

Each release-track appearance should be classifiable relative to the original programme, with provenance:
- original_programme_track — appears on the documented original programme;
- reissue_programme_track — same programme track on a later edition;
- bonus_track — added to a later edition, not on the original programme;
- alternate_take — a distinct performance/take added to a later edition;
- previously_unreleased_track — recording first issued on a later edition, when evidence supports that claim;
- expanded_edition_addition — later-added material whose more specific category is not established;
- compilation_appearance — appears on a compilation, not represented as an expanded edition of the original album;
- unresolved — relationship has not been established.

Do not infer that an additional track is an alternate take, outtake, or previously unreleased merely because it is absent from the original tracklist. The label and source must support the classification. A distinct performance of the same composition is a distinct recording; a repeat appearance of the same performance reuses the same recording identity.

### Public album presentation

The album page should foreground the original programme in its original sequence. A clearly separated Later editions & additional tracks section should group later editions chronologically and identify edition title and type; release date, territory, label, catalogue number, and format where known; original-programme tracks versus additional tracks; an explicit badge such as Reissue, Bonus track, Alternate take, or Expanded edition; and Spotify playback for the exact recording where a verified match exists.

Where a later edition changes the track order or includes only part of the original programme, show its actual edition tracklist separately. Do not imply that every later release is a complete reissue of the original album.

The interface should make it easy to discover extra music without making it look as though that music was on the original release.

## 3. Spotify identity and release-specific playback

Spotify track identity belongs to a recording match, not to an album title. A single recording can have multiple Spotify release appearances, and the same recording may be present on several Spotify albums. Preserve the verified Spotify track ID for the recording; Spotify album/release context used to discover or corroborate it; the exact release edition and track position where that relationship is known; and match evidence, confidence, and review state.

Do not select a Spotify album solely because its title resembles the original album. Compare its track programme and edition context. Spotify may expose bonus tracks and expanded editions that are absent from the original release; these are valuable discoveries, but they must be mapped to the appropriate later release edition and visibly labelled.

A Spotify match does not itself prove historical release classification or personnel. Keep those claims supported by suitable discographic evidence.

## 4. Publication contract

The public catalogue contains only recordings that pass the recording-level verification contract and have a verified, unique Spotify identity where Spotify playback is required. Release editions and their track appearances must also pass their own identity and provenance checks before being displayed as confirmed release history.

An unresolved later edition must not contaminate the verified original programme. It may remain in internal research state until its relationship and track mapping are established. Public presentation must never turn a candidate or uncertain association into a fact.

## 5. Cycle retrospective template

For every research cycle, record cohort size and selection rationale; albums completed, partially completed, blocked, and deduplicated; field-level completeness and publication pass rate; Spotify match rate, ambiguous matches, and false-positive corrections; sources used and successful discoveries by metadata field; recurring blockers and whether they were source-access, identity, evidence, or automation problems; time per album and manual intervention; exact playbook/code changes, rationale, expected outcome, and regression results; and next cohort size and selection strategy.

The retrospective is required after each initial 10-album cohort and at the same review interval after cohort sizes grow.

## 6. Implementation sequence

1. Enforce the verified-only public publication boundary.
2. Add a persistent intake/research-job model and resumable per-album state.
3. Implement cycle tracking, retrospective artifacts, and a versioned research playbook.
4. Add explicit release-edition lineage and release-track classification without changing original tracklists.
5. Extend Spotify matching to retain edition context and link recordings to multiple release appearances.
6. Update album pages to show original programme and later-edition additions separately.
7. Test with a controlled set of albums that have known reissues, bonus tracks, and alternate takes before scaling intake.

Existing release and release-track tables, release appearances, and the recording-first identity model are foundations to extend. Do not duplicate recordings just because they appear on another edition.