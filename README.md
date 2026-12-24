# Jazz Recording Atlas

> **Clean rebuild in progress (December 2026):** the previous catalog, research batches, caches, scripts, and workflows are being preserved under [`archive/legacy-system-2026-12-23/`](archive/legacy-system-2026-12-23/). The new album-first research workspace lives under [`data/rebuild/`](data/rebuild/). The live site's existing catalog remains unchanged while the new engine is tested; no new track is published until the entire album passes the new required-field gate and the expanded-edition tracks have been accounted for.

A recording-first jazz discography: performances, musicians, instruments, compositions, release history, provenance, and Spotify playback.

## Current public pilot

The active site catalogue contains 236 distinct recordings across 38 original-album programs, represented by 41 verified release appearances: *A Night in Tunisia*, *Bags & Trane*, *Blue Train*, *Blues & Roots*, *Brilliant Corners*, *Cookin’ With the Miles Davis Quintet*, *Duke Ellington & John Coltrane*, *Ella and Louis*, *Fuchsia Swing Song*, *Genius of Modern Music, Vol. 1*, *Giant Steps*, *In a Silent Way*, *Indestructible*, *Kind of Blue*, *Live at Birdland*, *Maiden Voyage*, *Midnight Blue*, *Miles: The New Miles Davis Quintet*, *Milestones*, *Mingus Ah Um*, *Moanin’*, *Money Jungle*, *Monk’s Music*, *Porgy and Bess*, *Saxophone Colossus*, *Sketches of Spain*, *Somethin’ Else*, *Steamin’ With the Miles Davis Quintet*, *Study in Brown*, *Sunday at the Village Vanguard*, *The Black Saint and the Sinner Lady*, *The Clown*, *The Shape of Jazz to Come*, *The Sidewinder*, *Time Out*, *Waltz for Debby*, *Workin’ With the Miles Davis Quintet*, and *Out to Lunch!*. Every published recording has a verified, unique Spotify track ID. The original 37,170-record pre-pilot catalogue is preserved under `archive/catalog-pre-pilot/`; it is not overwritten by the pilot. Curated four-album batches run through the continuous pipeline and publish atomically only after metadata, identity, Spotify, and regression checks pass.

## Current data pipeline

The GitHub Pages deployment initializes a temporary SQLite catalog, imports a starter set of recording candidates from the MusicBrainz web service, expands it through exhaustive paginated jazz-tag discovery, and exports those candidates to the site. The artist-seed pass has a per-artist request limit; the separate jazz-tag inventory pass has no default track-count ceiling and paces API requests to respect MusicBrainz service limits. Operators may set a positive `--max-recordings` value for a deliberate test run; `0` (the default) means continue through all available result pages.

**Important:** MusicBrainz recording artist credits are not complete session personnel. Imported entries are visibly marked as candidates; do not interpret those credits as a verified sideman list. Instrumentation, composer/lyricist credits, recording dates, original release chronology, and conflicting evidence require additional sources and review.

The seed roster and per-artist cap are maintained in `scripts/ingest_musicbrainz.py`. Run locally with:

```bash
python scripts/init_db.py
python scripts/ingest_musicbrainz.py --per-artist-limit 30
python scripts/ingest_musicbrainz_jazz_tag.py --db data/atlas.sqlite3 --max-recordings 0
python scripts/export_site.py --include-candidates
```

The public site is rebuilt from scratch on each deployment, so ingestion is repeatable and does not depend on a committed local database. MusicBrainz core data is offered under CC0; see [MusicBrainz data licensing](https://musicbrainz.org/doc/About/Data_License). The code license in this repository does not change the terms of third-party data or assets.

## Development

```bash
npm install
npm run dev
python -m unittest discover -s tests -v
npm run build
```

See [MusicBrainz bulk snapshot staging](docs/musicbrainz-bulk-snapshot-staging.md) for the resumable, checksum-verified bulk-data download procedure. See [the large-disk ingestion runbook](docs/musicbrainz-large-disk-run.md) for the automated full-snapshot workflow and runner requirements. See [docs/architecture.md](docs/architecture.md), [docs/data-model.md](docs/data-model.md), [docs/metadata-extension-contract.md](docs/metadata-extension-contract.md), [docs/sources-and-licensing.md](docs/sources-and-licensing.md), and [docs/metadata-source-hierarchy.md](docs/metadata-source-hierarchy.md) for the model, evidence policy, field-specific source hierarchy, and current metadata gaps. The [repository file guide](docs/repository-file-guide.md) explains the purpose of every tracked file and how to trace changes through the project.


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


## Wikipedia album metadata

The scheduled catalog refresh now collects structured album/track metadata from curated Wikipedia pages and links it conservatively to existing release editions as low-confidence candidate evidence. It preserves revision/citation provenance and keeps release dates, album recording periods, track durations, and work credits in their proper scopes. See [Wikipedia album evidence ingestion](docs/wikipedia-album-evidence-ingestion.md).

The Dig That Lick Jazz Encyclopedia dataset is a valuable early-jazz research lead, but its underlying CSV license is not confirmed; bulk import is disabled unless an explicit permission reference is supplied.


The first citation crawl surfaced 122 domains across 10 album pages; see [Wikipedia citation source audit](docs/wikipedia-citation-source-audit.md) for source-family counts and priorities.
