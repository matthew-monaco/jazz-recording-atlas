# Wikipedia album evidence ingestion

The catalog refresh now collects structured metadata from the curated Wikipedia album-page seed list and matches it conservatively to existing release editions. This is a candidate-evidence workflow, not an automatic canonical metadata importer.

## Collection and provenance

`scripts/collect_wikipedia_album_metadata.py` uses the MediaWiki API to fetch one current revision per page. It retains:

- page title, page ID, revision ID, revision timestamp, canonical URL, and retrieval time;
- album infobox values such as artist, release date, recorded period, studio, venue, genre, label, producer, and recorded-by credit;
- track listing values such as title, order, duration, writer, composer/music, lyricist, arranger, notes, and extras;
- tracklist template index and template locator, so original, reissue, and bonus tracklists are not flattened;
- citations grouped by page section.

The output JSONL includes CC BY-SA 4.0 attribution and is uploaded with the review report as a 30-day workflow artifact.

## Matching rules

`scripts/ingest_wikipedia_album_metadata.py` matches only to existing database entities:

1. Release title must match exactly after normalization.
2. The Wikipedia artist string must exactly match an existing release artist credit.
3. If Wikipedia supplies a release year and known release dates conflict, the album is left for review.
4. Multiple editions with the same title/artist remain ambiguous unless the year uniquely identifies one.
5. A track must match both normalized title and track number on the selected release to be linked. Unique-title/position mismatches and repeated titles remain for review. Pages with multiple tracklist templates are not linked at track level until the edition-to-tracklist relationship is explicit.
6. No release or recording is created from Wikipedia alone.

## Scope and evidence rules

| Wikipedia field | Stored as candidate evidence on | Explicitly not treated as |
|---|---|---|
| `released` | Release: `release_date_text` | Recording/session date |
| `recorded` | Release: `album_recorded_period_text` | Date for every track |
| `studio`, `venue` | Release: album-level studio/venue | Track-specific session location |
| `label`, `producer`, `genre` | Release | Recording-level facts |
| Track `length` | Release track: `duration_ms` | Canonical recording duration |
| Track `writer`, `music`, `lyrics`, `arranger` | Release track text assertions | Accepted work/person credits |

All assertions are low-confidence and have candidate status. The importer does not update canonical release dates, release-track durations, recording dates, recording durations, performer credits, composers, lyricists, or arrangers. Album-wide personnel are never copied to every track.

The recording export exposes matched evidence as `wikipediaEvidence`, including source page, revision, license, release context, track context, and citations; the recording detail view presents these as a separate Wikipedia research panel. Unmatched and ambiguous pages/tracks remain visible in `wikipedia-metadata-review.json`.

## Citation limitations

The collector groups citations by section, not by individual infobox parameter or track field. Therefore a citation listed under a section is a research lead, not proof that it supports every field in that section. Review the cited original source and exact scope before accepting any assertion. Prefer original liner notes, session sheets, label archives, institutional collections, and specialist discographies over unsourced Wikipedia statements.

## Running locally

```bash
python scripts/collect_wikipedia_album_metadata.py --input data/wikipedia-album-seeds.txt --output wikipedia-album-metadata.jsonl
python scripts/ingest_wikipedia_album_metadata.py --input wikipedia-album-metadata.jsonl --db data/atlas.sqlite3 --output wikipedia-metadata-review.json
```

The scheduled catalog refresh runs these steps after MusicBrainz release-history ingestion and any enabled Discogs release import, when release editions and release tracks are available for matching. The source review artifact is published separately; no facts are promoted automatically.
