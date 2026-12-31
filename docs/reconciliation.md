# Cross-catalogue recording reconciliation

The first reconciliation pass is intentionally **discovery-first**. It widens the candidate pool beyond exact title matching without changing recording identities.

## Run the Discogs ↔ MusicBrainz candidate audit

After the MusicBrainz and Discogs imports have populated `data/atlas.sqlite3`:

```bash
python scripts/audit_cross_catalogue_matches.py \
  --db data/atlas.sqlite3 \
  --output data/reconciliation/cross-catalogue-candidates.json
```

The audit compares unlinked Discogs release tracks with MusicBrainz recordings. It writes a JSON report with both source records, similarity components, duration difference, evidence signals, and an explicit unreviewed decision. It does not modify the database.

## Evidence model

- **Title:** Unicode/diacritic normalization, punctuation-insensitive token overlap, and character-sequence similarity.
- **Artist credit:** token overlap, spelling similarity, and token-order-independent comparison. Credits are evidence, not proof of identity.
- **Duration:** tolerates the greater of 5 seconds or 2% of the longer duration, to accommodate source rounding and mastering differences.
- **Recording date:** known, incompatible session dates exclude a pair; partial year/month/day values are compared at their stated precision.
- **Performance distinctions:** explicit take numbers, live/studio, mono/stereo, vocal/instrumental, rehearsal, alternate-take and remix markers are protected from fuzzy normalization. Conflicting or incomplete qualifier evidence is held out rather than silently merged.

The score is a sorting aid, not a probability and not merge authorization. Candidate classes are `high_confidence_candidate`, `review_candidate`, and `review_candidate_missing_duration`. Even high-confidence pairs remain unlinked until corroborated and reviewed.

## Scale and safety

Candidate generation uses shared title tokens and character trigrams to avoid an unrestricted all-pairs comparison. It is a candidate-generation stage, not a final entity-resolution model. The next stage should incorporate release-family overlap, label/catalogue numbers, Discogs master IDs, MusicBrainz/ISRC identifiers, track positions, composition identity, and source-specific take/session evidence. Conflicting source assertions remain independently stored.

No source dump is modified. No merge is applied by this audit. Any later consolidation should record a reversible merge decision and retain the original identifiers and provenance.
