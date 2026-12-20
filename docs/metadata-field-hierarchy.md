# Metadata field hierarchy

The atlas is recording-first, but release metadata belongs to a specific issue of a recording. Source priority is field-specific: a source that is authoritative for a label or catalog number is not automatically authoritative for a session date or performer lineup.

## Field-by-field source order

| Field | Preferred source order | Rules |
|---|---|---|
| Recording/session date | Original session logs, label session sheets and liner notes, institutional archives and specialist discographies; JTD for its exact piano-trio subset; MusicBrainz recording relationships as a lead | Discogs release date is not a recording date. Keep year/month/day precision and conflicts. |
| Recording personnel and instruments | Original session documentation and liner notes; specialist discographies and archives; JTD for its covered trio recordings; Discogs track-specific credits and explicitly track-ranged release credits; MusicBrainz recording artist credit | A recording artist credit is not a complete personnel list. Release-level credits without track scope are not copied onto every track. Keep imported credits as candidates until reviewed. |
| Leader / recording artist credit | MusicBrainz recording artist credit; original release and label documentation; Discogs release artist credit | Keep person, group and unresolved artist entities distinct from individual performers. |
| Composition, composer and lyricist | MusicBrainz recording-to-work relationships and work credits; original scores, publisher records and liner notes; explicit Discogs writer credits | Writer credits attach to the work, not automatically to every performance. Do not infer composer from performer. |
| Earliest known release date | MusicBrainz release tracklists and release dates; Discogs release appearances; label catalogs and archival discographies | Retain each release appearance. A reissue date is not the original release date. Candidate earlier dates require review; preserve precision. |
| Release title, tracklist and track position | MusicBrainz release/track relationships; Discogs release dump; label catalogs | Keep release appearances distinct. Link a track to a recording only when identity matching is sufficiently strong; retain unmatched tracks without guessing. |
| Label and catalog number | Exact release's MusicBrainz release data; Discogs label/catalog data; label catalogs and scans | These are release-level fields. Multiple labels/catalog numbers must not be collapsed into an invented value. |
| Release format, country and release date | Exact release's MusicBrainz release data; Discogs release data; label catalogs | Do not copy these fields onto the recording itself. Date precision is mandatory. |
| Track duration | MusicBrainz recording/release track duration; Discogs track duration; Spotify track metadata as a last-resort cross-check | Store per-release track duration separately. Fill a missing recording duration cautiously; never replace a populated duration without review. |
| Genre and style | Discogs release genre/style; MusicBrainz tags; curated specialist classification | Release tags remain release-level evidence unless there is independent evidence they describe the recording. |
| Person birth/death dates and identity | MusicBrainz artist identity and biographical relationships; Wikidata; authority files and institutional biographies | Keep aliases and external IDs. Preserve date precision and record conflicts rather than silently overwriting. |
| Recording identifiers (MBID, ISRC) | MusicBrainz recording identifiers; Discogs identifiers where their scope is explicit; Spotify ISRC only for match validation | Do not treat release barcodes or matrix/runout identifiers as recording ISRCs. |

## How fallback should work

1. Resolve the entity first: work, recording, release, person or group. Do not use a release-level value to fill a recording-level field by assumption.
2. For each field, inspect the highest-priority source with a value that has adequate scope and precision.
3. If it is absent, query the next source in that field's order. A source being present on the record does not count as evidence for every field.
4. Preserve every source claim in source_assertion, including URL/locator, retrieval time, confidence and candidate/accepted/disputed status.
5. Fill a canonical blank from a suitable fallback without overwriting an existing higher-priority value. If sources disagree, keep both assertions and flag the conflict.
6. Never promote candidate personnel, infer a full lineup from an album artist credit, or merge two performances solely because their titles match.

## Current implementation status

- MusicBrainz supplies the broad starter recording catalog, artist credits, works and identifiers.
- JTD supplies a higher-confidence but narrow piano-trio subset.
- MusicBrainz release-history ingestion supplies release appearances and tracklists.
- Wikidata supplies person identity/date enrichment, with conflicting values retained as assertions.
- Discogs monthly release-dump ingestion is being expanded to persist release-level title/date/country/label/catalog/format, genre/style tags, track positions and matched release appearances, in addition to candidate personnel credits.
- Spotify is a playback/matching enrichment, not a canonical discography source.

The coverage report must distinguish (a) a field missing from the canonical entity, (b) a populated field with no field-level source assertion, and (c) an asserted field with conflicting or review-only evidence. Whole-record provenance is not sufficient.
