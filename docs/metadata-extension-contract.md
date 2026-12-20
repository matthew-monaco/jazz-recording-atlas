# Metadata extension contract

This contract protects the catalogue's basic discography while allowing deeper session research to be added later.

## Stable catalogue fields

These remain first-class, independently queryable data and keep their existing meaning:

- **Track title** — the canonical recording title, with release-specific printed track titles retained on each release-track appearance.
- **Artist** — the credited artist or group name for the recording. This is not a list of every musician who performed.
- **Album title** — the title of each release appearance linked to the recording.
- **Album release year** — derived from that release's own date and precision, never from a recording/session date.
- **Track duration** — retain the canonical recording duration and each release-track appearance's duration separately when both are known.

The public interface presents one field named **Artist** and a separate **Personnel** section. Internal source-specific relationships may remain normalized; that implementation detail must not leak into confusing user-facing artist categories.

## Extension points already represented in the relational model

- A recording is the stable performance entity.
- `recording_artist_credit` stores the artist/group credited on a recording.
- `release` and `release_track` store album editions, printed track titles, release dates, and release-track durations. A release-track row can link to a recording without being the recording itself.
- `recording_credit` and `recording_credit_instrument` store individually sourced personnel and instruments.
- `recording_session` and `recording_session_track` store source-backed sessions and the explicit links from source-listed tracks to catalogue recordings.
- `source_assertion`, source IDs, external identifiers, and source locators retain evidence and identity.

Personnel and session records are additions connected by stable IDs. They must not become replacements for recording artist, release, release-track, title, date, or duration data. A session roster must not be copied onto every track merely because tracks share an album or date.

## Change and migration rules

1. Add new tables, nullable columns, relationships, or versioned export fields; do not repurpose an existing field to mean something different.
2. Never drop or recreate populated catalogue tables as part of an enrichment run. Schema changes require an explicit, ordered migration with a backup/rollback plan.
3. Imports are additive by default: fill missing values, append new source assertions and relationships, and retain conflicting claims for review. A correction that replaces an accepted value must record its source and rationale.
4. Keep recording identity, release identity, and session identity separate. Reissues and compilations remain separate releases; alternate performances remain separate recordings unless an explicit, reversible merge decision is recorded.
5. Keep source identifiers, source URLs/locators, date precision, confidence, and review status when adding personnel or session data.
6. The static export may add fields, but must preserve existing core keys and populated values. The pre-publication continuity audit is a required gate; explicit duplicate merges are the only allowed reason for a previously published recording ID to disappear.
7. Add regression tests for both sides of every extension: the new metadata must be linkable, and the existing core metadata must still be present and unchanged.

## Required regression boundary

The schema contract test creates a recording, its artist credit, a release and release-track appearance, personnel, and a session linked to that recording. It verifies that these are distinct relationships. This is intentionally a structural test: it does not claim that session/personnel ingestion is complete or that any candidate evidence is verified.
