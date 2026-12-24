# Recording Atlas rebuild contract

## Scope
The rebuild is a clean, album-at-a-time research pipeline. An album is a research/publication transaction; the durable identity unit is an individual recording. A composition (musical work), person, artist credit, group, release, and recording are separate entities.

The legacy snapshot at `archive/legacy-system-2026-12-23/` is read-only historical material. No legacy rows, queues, Spotify cache entries, or merge decisions are imported into the new catalog.

## Public track fields, in order
1. Original track title, with a separate normalized composition key for discovery (e.g. `Autumn Leaves (Take 3)` -> `autumn leaves`; retain the display title).
2. Track artist credit (person, group, or multiple credited names); never infer personnel from this field.
3. Earliest known release appearance, displayed `ALBUM TITLE, YYYY`. Later release appearances are chronological and displayed in an `ALSO APPEARS ON` disclosure.
4. Composer is required; lyricist is required whenever the work has one. An empty lyricist list is allowed only with an explicit, source-backed instrumental/no-lyrics status; unknown is incomplete. Each person is rendered `First Last (YYYY-YYYY)`; living people use `First Last (YYYY-)`. Traditional/Anonymous is allowed only when a source explicitly credits it.
5. Duration.
6. Complete track-specific personnel; render each performer `First Last (YYYY-YYYY), instrument` (comma before the instrument, no separator dash). Every named performer needs birth/death years and an instrument. Do not copy an unqualified session roster onto every track.
7. Recording date. This is optional for publication; if unavailable, display `not found yet`.
8. Optional Spotify track ID and official embed when available.

Publication requires album artist/title/earliest year and, for every track, title/artist/earliest release year, composer, duration, applicable lyricist credit or explicit no-lyrics/instrumental status, and track-specific personnel with instruments and life dates. Spotify IDs and recording dates are optional and never block publication.

## Release chronology and reissues
- Preserve the exact original release track order.
- Determine each recording's earliest sourced release date, not merely the album currently being researched.
- Record every known release appearance with release date, edition type, source, and track position.
- Expanded/later-edition tracks are appended after the original programme and carry a yellow label such as `from 1998 rerelease`. Release-group browsing discovers these additional recording IDs; until each candidate has completed the same metadata requirements, the publication validator blocks the entire album. Spotify is optional.
- A recording repeated on an edition remains one recording with another release appearance.
- Alternate takes are distinct recordings even when the title and work are the same.
- A reissue's later date never overwrites the recording's earliest release date.

## Source waterfall
Per field, collect MusicBrainz first. For any missing required field, try Discogs, then the album's Wikipedia page, then other free specialist/official sources. Only then use a time-boxed Google Custom Search request, capped at 60 seconds per missing field. Do not confuse source outage with a negative result. Record every attempt, source URL, locator, field, and result.

MusicBrainz lookups should batch related data through `inc=` relationships wherever possible. A process-wide throttle enforces no more than one request per second, with retries for 429/503 and transient server errors. Send a descriptive User-Agent.

## Person identity
Maintain one persistent people cache keyed primarily by MusicBrainz artist MBID, then Wikidata QID. Store aliases and instruments as relationships to the same person; Eric Dolphy playing bass clarinet and alto saxophone is one person. Resolve birth/death dates once through a MusicBrainz Wikidata URL relationship or Wikidata search, then cache the structured dates. Never attach life dates to group/artist-credit strings.

## Recording identity and duplicate policy
Prefer stable MusicBrainz recording MBIDs, ISRCs, matrix/catalog identifiers, and explicit source cross-references. Duration within two seconds is a supporting signal, not sufficient proof on its own. A conservative automatic match requires matching normalized work title, artist identity, exact performer identity set, compatible recording date, duration within two seconds, and no take/alternate-version marker. If any condition conflicts or multiple candidates exist, preserve both and log a possible duplicate for review. Explicit alternate takes are always separate recording identities.

## Publication gate
An album is published atomically only if every track has:
- a non-empty title and track artist;
- an earliest release year and a source-backed release appearance;
- at least one composer credit (including explicitly sourced Traditional/Anonymous);
- a positive duration;
- at least one source-backed individual performer with instrument(s);
- a track-specific performer roster with instruments and birth/death years for every named person;\n- a lyricist credit whenever applicable, or an explicit source-backed instrumental/no-lyrics status.

Recording date and Spotify ID may be absent. Unknown lyricist applicability blocks publication; confirmed no-lyrics/instrumental tracks pass without a lyricist. Producer/label details are lower priority and never block publication. No partial album publication.

## Research logs
Keep raw source responses/artifacts, per-field attempts, unresolved fields, and run summaries in `data/rebuild/research/`. The site receives only complete album transactions. Internal diagnostics describe missing fields plainly; do not invent public labels such as pending/verified.

## Spotify
First inspect MusicBrainz URL relationships for a Spotify track URL and use MusicBrainz ISRCs. Prefer the Spotify album URL relationship attached to the MusicBrainz release or release group, then fetch that album's public embed once and reconcile the complete tracklist by title, credited artist, track position, and duration. Prefer a direct Spotify track URL relationship when one exists. MusicBrainz ISRCs are retained as cross-check identifiers. If no album relationship exists, use a single batch album lookup rather than one search per track. Validate returned track name, artist, album context, duration, and a unique Spotify ID before accepting it. Never put Spotify credentials in the browser. MusicBrainz itself does not proxy or authenticate Spotify playback.

## Pilot and automation
The initial queue is Kind of Blue, Time Out, and Blue Train (roughly 21 original-program tracks). Each album is researched, validated, and reported separately. The first workflow runs manually and uploads evidence only; publication requires an explicit opt-in. After the user approves the metadata and frontend presentation, schedule one album per run and publish each complete album before starting the next. The Penguin 1001 guide queue is a later expansion, not part of this first test.

## Cross-catalogue release-history rule

A recording appearing on an expanded edition is not automatically a new addition
to that album. For each candidate bonus recording, the collector checks the
MusicBrainz recording's release list and excludes it from the album if the exact
recording was issued earlier outside the album's release group. This catches tracks
imported onto later reissues despite having an earlier home on another album or
compilation (for example, *Jazz Track* material appearing on later *Kind of Blue*
editions).

The check is cached by recording MBID within an album run, so repeated appearances
of the same recording incur only one MusicBrainz request. Exclusions, earlier-release
evidence, and lookup failures are retained in `release_history.excluded_candidates`.
If the lookup fails, the candidate is withheld rather than guessed into the album.
Alternate takes remain distinct recordings; alternate mixes remain appearances of
their corresponding performance.
