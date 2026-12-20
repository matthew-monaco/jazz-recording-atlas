# Jazz Recording Atlas

A recording-first jazz discography: performances, musicians, instruments, compositions, release history, provenance, and Spotify playback.

## Current data pipeline

The GitHub Actions refresh restores a persistent SQLite catalog and MusicBrainz jazz-tag scan checkpoint, imports a starter set of recording candidates, then advances the paginated jazz and related-subgenre community-tag inventory by a bounded number of pages per run (including swing, bebop, hard bop, cool jazz, free jazz, fusion, Latin jazz, vocal jazz, and other adjacent traditions). The inventory includes both year-partitioned recordings with first-release dates and a separate resumable query for recordings whose first-release date is missing. Each page is committed to SQLite before the next-page cursor is saved; the database and cursor are cached together so the next scheduled run resumes rather than starting over. The artist-seed pass has a per-artist request limit; the separate jazz-tag inventory pass has no default track-count ceiling. It advances 500 pages per scheduled run by default, with no overall recording cap. Operators may set a positive `--max-recordings` value for a deliberate test run; `0` means unlimited.

Discogs discovery is also configured to retain releases tagged with explicit jazz styles and a curated set of adjacent styles (bebop, hard bop, swing, Latin jazz, bossa nova, ragtime, and others). Generic terms such as “vocal” or “fusion” alone are not sufficient. The optional Discogs dump import remains separately controlled because the full monthly dump is large; release/style metadata is retained as source evidence and recording-level credits are only attached after conservative title, duration, and artist matching.

**Important:** MusicBrainz recording artist credits are not complete session personnel. Imported entries are visibly marked as candidates; do not interpret those credits as a verified sideman list. Instrumentation, composer/lyricist credits, recording dates, original release chronology, and conflicting evidence require additional sources and review.

The seed roster and per-artist cap are maintained in `scripts/ingest_musicbrainz.py`. Run locally with:

```bash
python scripts/init_db.py
python scripts/ingest_musicbrainz.py --per-artist-limit 30
python scripts/ingest_musicbrainz_jazz_tag.py --db data/atlas.sqlite3 --max-recordings 0 --checkpoint data/musicbrainz-jazz-tag-checkpoint.json --max-pages 500
python scripts/export_site.py --include-candidates
```

The public site is rebuilt from the restored catalog state on each deployment. GitHub Actions cache stores the working SQLite database and scan checkpoint together; the checkpoint is advanced only after a page has been committed. A continuity merge also retains previously published recording entries and non-empty evidence when a cache is unavailable or evicted, so a fresh working database cannot shrink the public catalog. Cache eviction may cause a rescan, but idempotent MusicBrainz identifiers prevent duplicate recording rows. MusicBrainz core data is offered under CC0; see [MusicBrainz data licensing](https://musicbrainz.org/doc/About/Data_License). The code license in this repository does not change the terms of third-party data or assets.

## Development

```bash
npm install
npm run dev
python -m unittest discover -s tests -v
npm run build
```

See [docs/architecture.md](docs/architecture.md), [docs/data-model.md](docs/data-model.md), [docs/sources-and-licensing.md](docs/sources-and-licensing.md), and [docs/metadata-source-hierarchy.md](docs/metadata-source-hierarchy.md) for the model, evidence policy, field-specific source hierarchy, and current metadata gaps.


## Credits and entity types

The catalog keeps individual people, musical groups, recording artist credits, and release/album artist credits distinct. A MusicBrainz recording artist credit is not treated as proof that every named artist performed on the session. It is stored in `recording_artist_credit` with a typed person/group/unresolved identity; only separately sourced individual personnel belong in `recording_credit`. Release-level artist credits have their own `release_artist_credit` relationship. Group names are displayed as a group tag, not as musicians. Unknown artist entity types remain unresolved instead of being guessed.

Title alphabetization ignores leading punctuation, apostrophes, parentheses, and brackets. Numeric-leading titles sort before A–Z; punctuation does not push a title ahead of A.


## Spotify matching and playback

Spotify matching runs only in the server-side GitHub Actions catalog refresh. It uses the Spotify Web API Client Credentials flow to search public track metadata; no Spotify user login or listening-history permission is requested. The Client Secret is never shipped to the browser. Confirmed track IDs are rendered with Spotify's official embedded player in the persistent bottom dock.

To enable matching, add these repository Actions secrets:

- `SPOTIFY_CLIENT_ID`
- `SPOTIFY_CLIENT_SECRET`

Create an app in the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard). Spotify's current Development Mode requirements include a Premium account for the developer. See [Client Credentials](https://developer.spotify.com/documentation/web-api/concepts/client-credentials-flow) and [Development Mode changes](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security).

The matcher processes up to 1,000 previously unmatched recordings per catalog refresh and stores results in `data/spotify-matches.json`, so routine rebuilds do not repeat completed searches. Strong matches are selected automatically; ambiguous candidates remain marked for review. Spotify API rate limits and quota-exceeded responses are handled explicitly.


## Wikipedia source discovery and specialist discographies

See [Wikipedia reference discovery](docs/wikipedia-reference-discovery.md) for the MediaWiki-based citation research queue, and [The Jazz Discography bulk-access research](docs/jazz-discography-data-access-research.md) for findings on TJD, historical editions, library access, and adjacent discography datasets.


## Specialist session discographies

A targeted BRIAN importer is implemented for session-scoped candidate evidence, but GitHub-hosted runners currently receive HTTP 403 from the selected report hosts, so it is not enabled in the scheduled refresh. A manual source-availability workflow records access status separately from metadata gaps. Matched source leads are included in recording exports as `sessionEvidence`, and the review queue reports matched, ambiguous, and unmatched tracks separately. See [specialist discography ingestion](docs/specialist-discography-ingestion.md) for matching rules and [The Jazz Discography bulk-access research](docs/jazz-discography-data-access-research.md) for TJD, library, and Rust edition findings. The importer does not turn session rosters into track credits, overwrite canonical recording dates/durations, or merge performances. A separate manual source-availability workflow checks report access when explicitly authorized.

Vinyl Standard is documented as a promising secondary research index, but its JSON has no explicit reuse license in the material reviewed; bulk ingestion is disabled pending permission.
