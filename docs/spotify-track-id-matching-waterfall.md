# Spotify track-ID matching waterfall

The album runner uses a fast-first waterfall: strongest, cheapest evidence first; independent fallbacks next; broad search last. Provider failures are isolated and every outcome is checkpointed.

## Ordered workflow

1. **MusicBrainz relationships and Spotify album embeds.** Use the pinned MusicBrainz release/recording and official Spotify embed. Match title/version, artist, duration and original position. The alternate embed parser reads the same response only if the primary parser extracts no tracks; it does not make a second page request.
2. **Spotify Web API album search and ordered tracklist.** Search album/artist/edition, fetch the complete paginated tracklist, and batch-match against the pinned edition.
3. **Spotify Web API hierarchical track search.** For unresolved tracks, try ISRC, exact title/artist, normalized title/credits, album context, broad title/artist, then title-only. Reject truncated and ambiguous results.
4. **Cross-catalogue resolvers (optional).** Sonovault tries ISRC detail and Spotify links; only when no ISRC exists does it use a narrow artist/title search. Musicfetch tries known ISRCs. Require title, artist, ISRC when exposed, and duration to agree. Missing keys are recorded as not_configured and skipped immediately.
5. **Spotify public-web search.** No-credential fallback, at most five targeted queries per unresolved recording: ISRC, exact title/artist, album context, normalized form, broad title/artist. It runs even after Spotify API quota failure. Require a unique strict match.
6. **Curated source-backed override.** Accept only a manually verified Spotify track URL with source locator and identity evidence.
7. **Review queue.** Preserve candidates and rejection reasons. Unresolved tracks remain review items; checkpoints and evidence are not discarded.

## Retry and timeout policy

- Fallback provider requests time out after 12 seconds; public search after 15 seconds.
- HTTP 403: retry the same request once after one second, then move on. Persistent 403 is treated as access denial.
- 5xx and transient network errors: retry once after one second, then move on.
- HTTP 429: retry once only when Retry-After is at most 3–4 seconds. Longer cooldowns are recorded as deferred and the workflow immediately tries the next independent source.
- HTTP 404 is a normal no-match for that identifier; continue to the next identifier/provider without retry.
- No repeated refreshes of the same page, long polling, or multi-minute inline waits.

## Other avenues assessed

- MusicBrainz ISRC and URL relationships: open metadata evidence.
- Sonovault: cross-platform Spotify links, ISRC lookup and artist/title search; API key and quota apply.
- Musicfetch: ISRC-to-Spotify resolver; API key and quota apply.
- Apple Music ISRC lookup: useful independent identity corroboration, but not a Spotify ID source.
- AcoustID/Chromaprint: identifies a supplied audio file and returns MusicBrainz metadata; still needs a Spotify crosswalk, so not a default for metadata-only research.
- Odesli public API: not used; the old public API was sunset in 2026.
- Deezer undocumented ISRC endpoint: not used as a production dependency because it lacks a stable documented contract.

## Acceptance rules

- Spotify IDs must be exactly 22 base-62 characters.
- Recording identity matters: alternate takes, live/studio performances, mono/stereo mixes and remasters stay distinct where evidence distinguishes them.
- Automatic acceptance requires a unique candidate with exact normalized title/version, compatible artist, duration within tolerance, and matching ISRC when exposed.
- Position disambiguates only within a pinned album edition. Conflicting ISRCs, missing identity fields, ambiguous candidates and incomplete searches never auto-match.
- Provider IDs are leads until recording metadata passes the same identity checks.

## Configuration

Add SONOVAULT_API_KEY and/or MUSICFETCH_API_KEY as repository Actions secrets to enable those optional resolvers. Without them, the workflow skips the provider and continues.

## Integration status

This branch orders the matching stages, bounds provider/public retries, caps public-search fanout, and includes matcher tests in the album workflow. CI must pass before merging.