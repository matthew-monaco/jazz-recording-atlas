# Jazz Recording Atlas

A recording-first jazz discography: performances, musicians, instruments, compositions, release history, provenance, and Spotify playback.

## Current data pipeline

The GitHub Pages deployment initializes a temporary SQLite catalog, imports a bounded starter set of recording candidates from the MusicBrainz web service, and exports those candidates to the site. The starter set is intentionally capped per artist and API requests are paced to respect MusicBrainz service limits.

**Important:** MusicBrainz recording artist credits are not complete session personnel. Imported entries are visibly marked as candidates; do not interpret those credits as a verified sideman list. Instrumentation, composer/lyricist credits, recording dates, original release chronology, and conflicting evidence require additional sources and review.

The seed roster and per-artist cap are maintained in `scripts/ingest_musicbrainz.py`. Run locally with:

```bash
python scripts/init_db.py
python scripts/ingest_musicbrainz.py --per-artist-limit 30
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

See [docs/architecture.md](docs/architecture.md), [docs/data-model.md](docs/data-model.md), and [docs/sources-and-licensing.md](docs/sources-and-licensing.md) for the model, evidence policy, and source strategy.
