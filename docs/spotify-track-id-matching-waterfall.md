# Spotify track-ID matching waterfall

The rebuild workflow must exhaust independent discovery methods before a missing
Spotify ID is treated as a terminal metadata gap. A provider outage, quota
response, empty search, or parser miss is an outcome for that strategy—not a
reason to stop the entire album's matching stage.

## Automatic waterfall

For each unresolved recording, the workflow runs these strategies in order and
records the result in the album report's `attempts` array.

1. **MusicBrainz relationship + known-release Spotify embeds.** Inspect
   MusicBrainz release/recording URL relationships, retrieve linked Spotify
   album embeds, and match by original release position, title/variant, artist,
   and duration. This is strongest when a pinned original release is known.
2. **Alternate Spotify embed extraction.** If the primary embed parser extracts
   no track objects, run `scripts/spotify_album_embed_match.py`'s parser against
   the same official embed response. Keep the pinned album and original
   programme order; never use position alone across an unpinned compilation.
3. **Spotify Web API album search + complete tracklist.** Search the exact
   album/artist/edition, fetch the paginated album tracklist, then batch-match
   unresolved recordings against track title, artist, duration, and position.
4. **Spotify Web API hierarchical track search.** Try ISRC first, then raw and
   normalized title/artist credits, album context, broader title/artist, and
   title-only queries. Reject truncated or ambiguous result sets.
5. **Spotify public web search.** Run the same tiered queries against Spotify's
   public search page when the Web API is quota-limited or unresolved. Require
   strict identity checks and record deferred/incomplete outcomes explicitly.
6. **Sonovault cross-catalogue resolver (optional).** With
   `SONOVAULT_API_KEY`, resolve known ISRCs to platform links; if no ISRC is
   available, search by artist/title and follow only a unique strict
   title/artist/duration candidate to its Spotify link. The provider's
   crosswalk is a lead; its returned recording metadata must agree before
   accepting the ID.
7. **Musicfetch ISRC resolver (optional).** With `MUSICFETCH_API_KEY`, query
   each known ISRC for Spotify links. Accept only when title, artist, ISRC, and
   duration agree. No ISRC means this provider is skipped, not guessed.
8. **Source-backed manual override.** Only use a curated Spotify track URL
   whose title, artist, recording version, and duration were independently
   checked. Store the source URL and locator in the album manifest.
9. **Review queue, not album failure.** Preserve all candidates, queries,
   source responses, and rejection reasons. An unresolved track is marked
   `needs_review`; the workflow must not discard evidence or claim every
   strategy was tried if any strategy was skipped or unavailable.

## New external avenues evaluated

- **MusicBrainz ISRC lookup and URL relationships** are free metadata evidence
  and already part of the project's MusicBrainz-first research. MusicBrainz
  documents recording lookup by ISRC and external URL relationships.
- **Sonovault** provides ISRC lookup, artist/title search, bulk resolution, and
  a cross-platform links endpoint with Spotify IDs. The workflow adapter is
  optional and requires a repository Actions secret.
- **Musicfetch** provides an ISRC endpoint that can return Spotify and other
  service links. Its adapter is optional and requires a repository Actions
  secret.
- **Apple Music catalog ISRC lookup** can independently confirm a recording
  and enrich metadata, but Apple Music IDs are not Spotify IDs. It is useful
  as an identity corroborator if a later crosswalk adapter is added.
- **AcoustID/Chromaprint** can identify an audio file and return MusicBrainz
  recording metadata. It requires a legally obtained audio file and still
  needs a Spotify crosswalk; it is not a direct Spotify-ID lookup.
- **Odesli/Songlink public API** is not a dependable new dependency: its
  v1-alpha.1 API was scheduled to sunset on July 31, 2026. Public landing pages
  remain, but they are not a stable machine API.
- **Deezer's undocumented ISRC endpoint** exists in community reports but is
  not a documented stable API and may return only one of multiple recordings
  sharing an ISRC. It should not be an automatic source of truth.

## Acceptance and safety rules

- A Spotify ID must be exactly 22 base-62 characters and resolve to a Spotify
  track URL.
- Matching is recording-specific, not just composition-title-specific.
  Alternate takes, live/studio versions, mono/stereo versions, and remasters
  must remain distinct where the source evidence distinguishes them.
- Strong automatic acceptance requires exact normalized title/variant,
  compatible artist credit, duration within the configured tolerance, and
  matching ISRC when the source exposes one. Position is a disambiguator only
  within a pinned album edition.
- Multiple candidates, missing identity fields, mismatched ISRCs, and
  incomplete/truncated searches never auto-match.
- Every strategy records one of `matched`, `no_match`, `ambiguous`,
  `needs_review`, `not_configured`, `deferred`, `incomplete_search`, or
  `unavailable`. Only a successful validated match fills
  `spotify_track_id`.
- API quota failures must not prevent independent public-search or
  cross-catalogue strategies from running. Provider failures are isolated per
  provider and per track.
- Add `SONOVAULT_API_KEY` and/or `MUSICFETCH_API_KEY` to repository Actions
  secrets to enable those optional tiers. Without them, the report records
  `not_configured` and continues safely.

## Current integration status in this branch

- The normal album runner already contains the MusicBrainz relationship/Spotify
  embed, Spotify API album batch, and hierarchical Spotify API stages.
- The alternate embed parser is now called when the primary parser extracts no
  tracks.
- Spotify public-web search is now invoked after the API stages, including
  after Spotify API quota exhaustion.
- Sonovault and Musicfetch adapters are now called for unresolved tracks when
  their Actions secrets are configured.
- Their tests are added to the album workflow test step. A green CI run is
  required before merging; this branch has not yet been validated by CI.
