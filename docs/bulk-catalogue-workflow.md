# Bulk MusicBrainz candidate catalogue

This workflow is deliberately separate from GitHub Pages. The full MusicBrainz
database is a local research/staging workload; only complete, individually
validated albums are exported to the public Atlas catalogue.

## Data source and hardware

Reuse the tested bulk importer and evidence SQL in
[matthew-monaco/jazz-recording-archive](https://github.com/matthew-monaco/jazz-recording-archive).
Its `docs/BULK_MUSICBRAINZ_PIPELINE.md` pins the importer and MusicBrainz schema,
checks the dump schema sequence, and documents the first-import safeguards.
The documented full core snapshot is approximately 10–15 GB compressed and the
PostgreSQL database may require 100–160 GB. Do not run this import in GitHub Actions
or commit the dump/database to either repository.

The MusicBrainz core database is CC0. This workflow intentionally starts with core
data only. Do not add MusicBrainz derived tags, ratings, annotations or search indexes
without separately resolving their CC BY-NC-SA terms and attribution.

## Build the evidence export

1. Follow the archive repository's **First import** instructions on the workstation
   with PostgreSQL 18+, Docker, and sufficient free disk. Use a fresh database.
2. Export Jazz Search's discovered recording MBIDs to a one-column UTF-8 file. The
   Jazz Search export is a discovery seed, not a complete definition of jazz:

   ```bash
   python - <<'PY'
   import gzip, json
   source = "PATH/TO/jazz-search/data/jazz.json.gz"
   with gzip.open(source, "rt", encoding="utf-8") as stream:
       data = json.load(stream)
   ids = sorted({row["i"].lower() for row in data.get("recs", []) if row.get("i")})
   with open("jazz-recording-mbids.txt", "w", encoding="ascii") as output:
       output.write("\n".join(ids) + "\n")
   print(f"Wrote {len(ids)} unique recording MBIDs")
   PY
   ```

3. From the archive repository, run the source-preserving SQL exports:

   ```bash
   MB_DATABASE_URL='postgresql://USER:PASSWORD@localhost:5432/jazz_archive' \
     bash scripts/export_musicbrainz_evidence.sh \
     /path/to/jazz-recording-mbids.txt \
     /path/to/musicbrainz-evidence
   ```

   The export contains recording core, release/track appearances, work credits,
   recording-to-artist relationships and typed attributes, direct instrument links,
   session/event/place clues, and existing MusicBrainz-linked Spotify track IDs.
   Keep the CSV files and their source identifiers together.

## Build Atlas album candidates

From the Atlas repository:

```bash
python scripts/build_bulk_album_candidates.py \
  --evidence-dir /path/to/musicbrainz-evidence \
  --output /path/to/atlas-bulk-candidates.json
```

The builder groups appearances by MusicBrainz release-group ID, preserves the
candidate original-release track order and later additions separately, and emits
an exact missing-requirement count for each album. It retains candidate composers,
lyricists, personnel/instrument relationships, person life-date candidates, ISRCs,
recording durations, release appearances, and optional Spotify IDs.

The same per-field tiering is available for the current hand-researched report set:

```bash
python scripts/audit_rebuild_completeness.py \
  --directory data/rebuild/research \
  --output /path/to/atlas-completeness-audit.json
```

The same audit is refreshed automatically by every album research workflow and committed at `data/rebuild/completeness-audit.json`. It groups candidates by the number of missing individual required fields and lists the exact track/person/field gaps. The result is a **research queue**, not a publishable catalogue. MusicBrainz artist
credits are not complete session personnel; recording-to-artist relationships are
not proof that every person played on every take; relationship attributes require
interpretation; MusicBrainz first-release dates are candidates, not proof of the
historical earliest issue. An empty lyricist result remains unknown, never silently
"no lyricist". Session dates are evidence clues only and do not block publication.

## Publication path

For each selected candidate album, perform the existing Atlas album research:
resolve recording identities, verify the original programme and all later-edition
additions, retain track-specific personnel only, establish composer and lyricist
applicability, and resolve birth/death years without merging homonyms. The entire
album must pass:

```bash
python scripts/validate_rebuild_album.py data/rebuild/research/ALBUM_ID.json
python scripts/export_rebuild_catalog.py --report data/rebuild/research/ALBUM_ID.json
```

The validator publishes whole albums only. Spotify IDs and recording dates are
optional. Every applicable composer, lyricist and performer needs life dates; every
performer needs an instrument. A track with unknown lyricist applicability remains
incomplete. The live website receives only the complete export, never the bulk
database or incomplete candidate catalogue.
