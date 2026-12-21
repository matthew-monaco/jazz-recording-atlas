# Metadata source hierarchy and gap-filling policy

The catalogue is recording-first and source selection is **field-specific**. The system must not apply one global ranking to all metadata: MusicBrainz is an excellent structured source for release/recording/work identities and relationships, but a specialist sessionography or original liner note may be the strongest source for a session roster or recording date.

## Operational source order

The default order is low-friction structured metadata first, followed by article/label evidence, then specialist sessionographies and archival material. A source is queried only for fields it can actually support. The runtime registry is `scripts/metadata_source_policy.py`; its statuses distinguish fully integrated sources from partial integrations and planned ones.

| Field | Ordered source strategy | Important boundary |
|---|---|---|
| Recording identity | MusicBrainz release-group/release/recording IDs → Wikipedia original-program tracklist and cited references → label discography/sessionography | A track title or same composition never proves two performances are identical. |
| Composition identity | MusicBrainz recording→work relationship → Wikipedia tracklist writer credits → label/publisher/rights records → original liner notes | Work identity is separate from recording identity. |
| Session date | MusicBrainz recording/session/event relationships when present → Wikipedia Recording section and citations → official artist/label session notes → Jazzdisco/RVG and other specialist discographies → original liner notes | Never substitute an album release date or reissue date for a session date. Keep precision. |
| Venue/studio/location | MusicBrainz recording-level relationships when present → Wikipedia infobox/recording section → official label/artist material → specialist sessionography → liner notes | Release country is not recording location. |
| Personnel | MusicBrainz explicit recording-level performer relationships → Wikipedia Personnel section → official label/artist material → Jazzdisco/RVG specialist sessionographies → original liner notes → Discogs track credits | Recording artist credits and band membership are not personnel. Album/session rosters are linked to tracks only when the source maps them to those tracks. |
| Instruments | MusicBrainz performer relationship attributes → Wikipedia/official track/session credits → specialist sessionography → liner notes → Discogs track credits | Do not infer instruments from an artist profile or ensemble role. |
| Duration | MusicBrainz recording length → original-release track duration / label source → Discogs release-track duration → Spotify cross-check | Preserve recording duration separately from edition-specific track duration. |
| Composer/lyricist | MusicBrainz work artist relationships → Wikipedia track-level writers → label/publisher/rights sources → original liner notes → Discogs credits | Composer/lyricist credits belong to the composition/work, not the recording's performer list. |
| Release appearances/tracklist | MusicBrainz release track relationships and paginated browse → Discogs release database → official label catalogue | A release-track appearance is not itself a new recording. |
| Release date/label/catalogue/format/country | MusicBrainz exact release → Wikipedia/label catalogue → Discogs edition record | Release date is not session date; country and catalog number describe the edition. |
| Person identity/life dates | MusicBrainz artist entity → Wikidata with references → official artist/estate biography | Resolve identities by stable identifiers, not name alone. |

## MusicBrainz implementation requirements

Use the maintained Web Service v2 API (`https://musicbrainz.org/ws/2`), not deprecated v1. Use search only to discover candidate MBIDs; then perform exact entity lookups and browse relationships:

1. Search release-group/release candidates by exact album title and artist.
2. Look up candidate releases with `recordings+media+labels+artist-credits` and recording-level/work relationship includes.
3. Validate the full expected original-program tracklist, artist credit, date, territory and format before selecting a release. A pinned MBID is not trusted until it passes the same checks.
4. Use the release's linked recording MBIDs as the primary recording identity source. Search individual recordings only when a release-track row lacks an ID, and require exact release membership before accepting the match.
5. Look up recordings with artist credits, recording-level relationships, work relationships, ISRCs and URLs. Look up/browse works with artist relationships for composer/lyricist roles.
6. MusicBrainz lookups return at most 25 linked entities for some includes; use paginated browse requests for complete release/work history.
7. Keep recording artist credits separate from individual session personnel. Only explicit recording-level performer relationships may populate the MusicBrainz personnel importer.
8. Send a meaningful User-Agent, pace requests to at most one per second, and honor Retry-After/backoff for 429/503 responses. Ordinary read-only API access does not require an API key.

## Gap-filling execution

For each recording and field:

1. Build a field-level gap list, retaining the target recording/work/release IDs.
2. Query the first source in that field's priority list.
3. Distinguish `found`, `not_found`, `ambiguous`, `source_unavailable`, and `not_queried`. A timeout/403/empty API response is not a genuine no-result.
4. If genuinely absent, move to the next source; if unavailable, record the error and continue with other sources without marking the field absent.
5. Store every claim with source, URL, exact locator, observed time, precision, confidence, and review status.
6. Compare only claims about the same entity and field. Do not transfer an assertion from a different take, live performance, reissue, or composition.
7. Promote only under the field's acceptance rule. Preserve conflicts and source history.
8. Re-run the gap audit and report fields filled, still missing, ambiguous, unavailable, and disputed.

## Current integration status

- MusicBrainz Web Service v2 is integrated for release/recording/work identity and release history; the pilot is being extended to consume explicit recording-level personnel relationships as well.
- Wikipedia article/tracklist/personnel extraction is integrated. The collector retains revision/citation provenance and now has a parse-endpoint fallback when revision slots are unavailable.
- Rudy Van Gelder Discography and Jazzdisco have targeted pilot integrations for the *Moanin’* session; they are not yet a universal crawl.
- Discogs, Wikidata, and Spotify are integrated for their appropriate domains, but they are not substitutes for session-specific personnel/session dates.
- Official label/artist sources are partially integrated through curated references in the pilot manifest.
- Rights databases and original liner-note digitization remain planned sources.

## Acceptance and preservation rules

- Keep original source wording and locator details.
- Keep release, release-track, recording, work, and session entities separate.
- Do not promote recording artist credits to personnel automatically.
- Do not merge recordings solely by title, duration, album name, or similar metadata.
- Prefer a precise, evidenced partial date over an invented full date.
- A missing field stays explicitly missing until a source provides evidence.
- Never delete or replace the pre-pilot catalogue as part of metadata enrichment; all pilot builds remain isolated until explicitly approved.
