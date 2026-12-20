# Metadata source hierarchy and gap-filling policy

The atlas is recording-first. Source priority is defined per field, not as one global ranking: a source that is excellent for release editions may be weak evidence for a recording session.

## Field-level source hierarchy

| Metadata field | Preferred source | Fallbacks, in order | Important boundary |
|---|---|---|---|
| Recording/session date | Session-specific jazz discographies and documented sessionographies (starting with Jazz Discography Project where coverage exists) | MusicBrainz recording events and dated session records; original label liner notes/catalogues; reputable artist or label archives; documented books/articles | Never substitute an album/reissue date for a session date. Store precision and evidence. |
| Recording venue/studio, city, country | Session-specific discographies and sessionographies | Original liner notes; label archives; reputable biographies/books and venue/studio archives | A release country is not a recording country or studio location. |
| Performing personnel | Session-specific discographies and original session documentation | Original liner notes; MusicBrainz recording-level personnel relationships where explicitly represented; Discogs track-level credits as candidates | MusicBrainz artist credits identify credited recording artists, not necessarily every sideman. Do not infer personnel from group membership alone. |
| Instrument played by each musician | Session documentation and original liner notes | Specialist discographies; Discogs track-level role credits as candidates; carefully sourced artist/session references | Preserve the exact role text and evidence. Do not infer an instrument from an artist's general profile. |
| Recording duration | MusicBrainz recording duration | Discogs matched track duration; Spotify track duration only as a release-track cross-check | Track duration may vary by edit, remaster, or release. Keep release-track and recording durations distinguishable. |
| Composition and lyricist credits | MusicBrainz work relationships | Copyright/performing-rights databases and original score/liner-note credits; reputable publisher/label catalogues; Discogs release credits as candidates | Keep composition credits attached to the work, not confused with performers on a recording. |
| Release appearances and tracklists | MusicBrainz releases and release-track relationships | Discogs monthly release dump; official label catalogues and reissue archives | A release appearance is not a distinct recording. Preserve editions and track positions. |
| Release date, label, catalogue number, format, country | MusicBrainz release data | Discogs monthly release dump; official label catalogues and physical-edition documentation | Keep release date separate from recording/session date. Store date precision. |
| Genre and style | MusicBrainz genre/tag data and editorially reviewed classification | Discogs genre/style tags; specialist discographies | Discogs styles are release-level classifications and should not automatically overwrite recording-level genre. |
| ISRC and external identifiers | MusicBrainz identifier observations and official identifiers | Spotify track metadata and release-level identifiers | Identifier matches are evidence for identity, not proof that two recordings are the same performance. |
| Musician identity and life dates | MusicBrainz person entities | Wikidata with references; authoritative artist/estate/label biographies | Resolve identity before merging people; names alone are not sufficient. |

The executable priority registry lives in `scripts/metadata_source_policy.py`. The audit includes each field's ordered sources and marks which are already integrated versus planned. This is a policy registry and reporting aid; the pipeline does not yet automatically query every fallback source or persist per-record no-result states.

## How gap filling should work

1. Audit each desired field independently and retain the affected recording IDs.
2. For each missing field, query the preferred source first.
3. If the source has no value (not merely a temporary error), try the next source in that field's fallback chain.
4. Save every returned value with source, source URL/locator, precision, confidence, observation time, and candidate/accepted/disputed status.
5. Compare competing assertions. Prefer a higher-priority source only when it actually addresses the same entity and field.
6. Promote a candidate into canonical metadata only under the field's acceptance rules. Never silently replace stronger or curated evidence.
7. Re-run the audit and report the number of gaps closed, unresolved, and newly disputed.

A source outage or rate limit is not evidence that a field is absent. Record retrieval failures separately from genuine no-result outcomes so the fallback chain can retry later.

## Current known limitations and priority gaps

- Recording/session date coverage is materially incomplete; release dates must not be counted as session dates.
- Recording venue/studio and geographic session details are not yet represented as first-class recording fields in the schema/export. They need a dedicated model before systematic ingestion.
- MusicBrainz recording artist credits are not a complete personnel list. Track-level personnel and instrument coverage require session-specific sources.
- Discogs is currently strongest as a source for release editions, tracklists, labels, catalogue numbers, formats, countries, genre/style tags, and candidate release credits. Its release date describes an edition, not necessarily the recording session or first issue.
- Record-level provenance and field-level source assertions are now exported separately. Field-level source coverage is still incomplete wherever an importer has not yet written assertions for a populated canonical field; those values must not be attributed to every source listed on the record.
- The audit now attaches a field-specific source priority list, with integrated and planned sources clearly distinguished. Automated fallback execution and durable per-record no-result/retry states remain future pipeline work.

## Acceptance and preservation rules

- Keep original source wording and locator details.
- Keep release entities and recording entities separate.
- Do not promote Discogs candidate performer credits to verified automatically.
- Do not merge duplicate recordings based only on title/artist similarity; preserve alternate takes and distinct performances.
- Prefer a precise, evidenced partial date over an invented full date.
- A missing field stays missing until a source provides evidence; do not manufacture completeness.
