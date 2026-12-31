# Cross-catalogue recording reconciliation

The reconciliation pipeline separates **safe exact linking** from **fuzzy discovery**. The same jazz-aware scoring is now shared by the MusicBrainz duplicate audit and the Discogs ↔ MusicBrainz audit, so title normalization, artist-credit variation, duration bounds, and performance warnings are consistent across both. Existing automatic Discogs-to-MusicBrainz links now require a track-level artist credit as well as exact normalized title and close duration. Album-level artist credits alone cannot auto-link an individual track. The fuzzy audit then widens discovery for the unmatched remainder without changing recording identities.

## Run the Discogs ↔ MusicBrainz candidate audit

After the MusicBrainz and Discogs imports have populated `data/atlas.sqlite3`:

```bash
python scripts/audit_cross_catalogue_matches.py \
  --db data/atlas.sqlite3 \
  --output data/reconciliation/cross-catalogue-candidates.json
```

The audit compares unlinked Discogs release tracks with MusicBrainz recordings. It writes a JSON report with both source records, similarity components, duration difference, evidence signals, and an explicit unreviewed decision. It does not modify the database.

## Evidence model

- **Title:** Unicode/diacritic normalization, punctuation-insensitive token overlap, token-order comparison, and character-sequence similarity. Leading articles and known suffix/parenthetical performance annotations are normalized; arbitrary subtitles are preserved. A one-word or surname overlap is not enough.
- **Artist credit:** token overlap, spelling similarity, and token-order-independent comparison. Discogs track-level artist credits are now preserved separately on each release track and take precedence. If only the album artist is known, the candidate is explicitly marked as using weaker release-level fallback evidence and must meet stricter similarity thresholds.
- **Duration:** allows the greater of 4 seconds or 1.5% of the longer duration, capped at 10 seconds. This accounts for whole-second Discogs durations versus millisecond MusicBrainz durations without allowing a loose percentage window on long tracks. Differences up to 30 seconds can still surface as review-only duration variants when title and artist evidence are exceptionally strong. Within the MusicBrainz duplicate audit, the existing 3-second tolerance remains in force; a shared release-track position can surface a missing-duration pair for review.
- **Recording date:** incompatible known session dates are surfaced as a conflict requiring source review, not treated as absolute proof of different recordings. Dates can themselves be wrong or refer to different recording-session conventions.
- **Performance distinctions:** different explicit take numbers and contradictory live/studio or vocal/instrumental markers are hard exclusions. Mono/stereo differences are review warnings because they may be alternate mixes of the same performance. Alternate-take, rehearsal, remix, and radio-edit qualifiers that appear on only one source become review warnings rather than disappearing during normalization.

The score is a sorting aid, not a probability and not merge authorization. Candidate classes are `high_confidence_candidate`, `review_candidate`, and `review_candidate_missing_duration`. Even high-confidence pairs remain unlinked until corroborated and reviewed. In the MusicBrainz duplicate report, a date or performance-qualifier disagreement remains visible as a review candidate and does not receive a suggested canonical ID.

## Scale and safety

Candidate generation uses shared title tokens and character trigrams to avoid an unrestricted all-pairs comparison. It is a candidate-generation stage, not a final entity-resolution model. The next stage should incorporate release-family overlap, label/catalogue numbers, Discogs master IDs, MusicBrainz/ISRC identifiers, track positions, composition identity, and source-specific take/session evidence. Conflicting source assertions remain independently stored.

No source dump is modified. The exact importer only links when track-level credit corroborates title and duration. The fuzzy audit itself remains read-only and does not merge records. Any later consolidation should record a reversible merge decision and retain the original identifiers and provenance.
