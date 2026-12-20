# Data tooling

Raw downloads are not committed by default. Keep credentials in environment variables and never commit tokens.

## Setup

    python -m venv .venv
    # Windows: .venv\\Scripts\\activate
    # macOS/Linux: source .venv/bin/activate
    pip install -r requirements.txt

## Utilities

- init_db.py creates the SQLite database from data/schema.sql.
- export_site.py exports curated recording rows to the static site's JSON contract.
- normalize.py provides conservative text and duration normalization for candidate matching.
- parse_discogs.py streams the official Discogs monthly release XML dump and retains Jazz release metadata and track-level credits.
- ingest_discogs.py conservatively links Discogs track credits to existing MusicBrainz recordings and stores performer credits as candidates with source assertions.

## Discogs release-credit enrichment

The Discogs importer is deliberately conservative:

- A track must have an exact normalized title, a duration within three seconds, and an overlapping artist credit.
- If more than one catalog recording satisfies those conditions, the track is skipped rather than guessed.
- Track-level performer credits are preferred. Release-level credits are only applied when Discogs explicitly supplies track positions or a track range.
- Non-performance roles (for example, producer or written-by) are not converted into performer/instrument credits.
- Imported personnel and source assertions remain `candidate`; the importer never verifies a recording or merges recordings.
- Discogs release metadata is stored on a distinct release entity: release date with precision, country, label, catalog number, format, genre/style tags, identifiers, track positions, and release-track durations. Tracks link to canonical recordings only when the conservative title/duration/artist match is unique; unmatched tracks remain available as unlinked release tracks.
- Release-level fields never overwrite an unrelated recording-level field. A matched Discogs track can supply a candidate duration or earlier-release-date assertion, but existing populated values are preserved and earlier chronology remains reviewable.
- Existing Discogs artist identifiers take precedence over name matching. Different Discogs artist IDs are not merged solely because their names match; ambiguous name-only person matches are skipped.
- Imports are designed to be repeatable. Raw dump files are streamed and should not be committed to the repository.

Run against a local compressed dump:

    python scripts/ingest_discogs.py --input /path/to/discogs_releases.xml.gz --db data/atlas.sqlite3 --limit 250

Run against the newest available monthly dump:

    python scripts/ingest_discogs.py --db data/atlas.sqlite3 --limit 250

Omit `--limit` for the full Jazz release scan. The production catalog refresh keeps this expensive stage disabled unless explicitly selected through the workflow's manual dispatch input.

Future ingestion adapters should load source dumps into staging and create source assertions. Do not directly promote unreviewed bulk rows to verified public records.

## Spotify matching

MusicBrainz recording ingestion preserves ISRCs in `recording_identifier_observation`. The Spotify matcher now uses the first valid MusicBrainz ISRC as its preferred Spotify Search query (`isrc:...`), then falls back to the existing title/artist query only when the ISRC search returns no tracks. Candidate ranking still checks title, credited artists, and duration; an automatic match additionally requires an exact returned ISRC and a conservative score/margin. Otherwise the result remains a review candidate.

Matching is resumable: successful, not-found, and review outcomes are cached and applied by recording ID, so subsequent refreshes work through the remaining unmatched catalog rather than restarting completed work. Spotify quota exhaustion saves progress and does not fail the catalog refresh. The scheduled workflow currently processes up to 1,000 eligible recordings per refresh when `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` are configured.

Run a bounded batch locally:

    python scripts/spotify_match.py --limit 1000 --pause 0.25

Omit `--limit` to process all eligible recordings. Spotify Search is still one lookup per recording (or an ISRC lookup followed by a title fallback); Spotify's multi-track metadata endpoint, where available to an app, only retrieves details for IDs already known and does not discover matching IDs. Keep the match cache private to the project's permitted metadata workflow and retain the Spotify URL for attribution.
