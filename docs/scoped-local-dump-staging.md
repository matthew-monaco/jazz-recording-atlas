# Scoped local dump staging

The local-dump workflow is intentionally narrower than a general self-hosted
runner. It does not inventory or scan the E: drive.

## Explicitly approved Discogs inputs

The workflow opens exactly these two files inside the saved dump folder:

- `E:\MusicBrainzShadow\discogs-dumps\2026-12-01\discogs_20261201_releases.xml.gz`
- `E:\MusicBrainzShadow\discogs-dumps\2026-12-01\discogs_20261201_masters.xml.gz`

The releases parser streams the compressed XML and retains Jazz release records,
including track-level artist credits, labels, catalogue numbers, master IDs,
release identifiers, and track positions.

The masters parser streams the separate Masters XML and retains Jazz master
records, including the Discogs `main_release` pointer, title, year, artists,
genres, and styles. This gives the family audit a second, distinct source claim
about which edition Discogs designates as its main release.

The Masters stage runs first. Its Jazz Master IDs are then used while streaming
the releases dump, so editions linked to a Jazz Master are retained even when
that particular release record lacks Jazz genre/style tags. This improves family
coverage without opening the artists or labels dumps.

The workflow does not open the artists or labels dumps, enumerate the source
directory, or inspect any other path on E:.

## Derived output

All staged data, the derived database, and summaries are written inside the checked-out repository's `artifacts/` directory on the runner workspace. The workflow refuses to run if that workspace is on E:, so it does not create or inspect any other E: path. These outputs are uploaded to GitHub as a time-limited Actions artifact:

- `artifacts\discogs-2026-12-01\jazz-releases.jsonl`
- `artifacts\discogs-2026-12-01\stage-summary.json`
- `artifacts\discogs-2026-12-01\jazz-masters.jsonl`
- `artifacts\discogs-2026-12-01\masters-stage-summary.json`
- `artifacts\atlas.sqlite3`
- `artifacts\discogs-2026-12-01\master-family-candidates.json`
- `artifacts\discogs-2026-12-01\family-pipeline-summary.json`

Both source archives are opened read-only. Temporary and final output files are
created only in the runner workspace; the source dump folder is never used for output. No source file is renamed, moved,
truncated, or deleted. A failed parse removes only the temporary derived output.

## MusicBrainz archive completion check

The previously observed MusicBrainz release archive is:

`E:\\MusicBrainzShadow\\runner-work\\jazz-recording-atlas\\_musicbrainz_shadow\\data\\raw\\musicbrainz\\archives\\release.tar.xz.partial`

Its last recorded size was 23,818,877,904 bytes, but the `.partial` suffix means its completion was not established. The new manual-only workflow `Verify approved MusicBrainz release archive` checks only this exact file. It streams the XZ data to completion, verifies the XZ end marker/checksums and the first tar header, and confirms the file size and modification time did not change during the check. It does not extract files or write anything to E:.

A successful result confirms that the file is a complete, readable XZ-compressed tar archive even if the filename still ends in `.partial`. A failed result leaves the file untouched and reports that completion is unconfirmed. The workflow uses the same dedicated `atlas-dumps` runner and is manual-only; it cannot run until that runner is registered. It does not search `E:\\MusicBrainzDumps` or any other folder.

## Reusing the staged data

The importer consumes the staged release JSONL directly, so the large compressed
releases XML does not need to be decompressed and parsed again for every database
build:

```powershell
python scripts/ingest_discogs.py `
  --input 'artifacts\discogs-2026-12-01\jazz-releases.jsonl' `
  --input-format jsonl `
  --db 'artifacts\atlas.sqlite3'
```

Run this only after the MusicBrainz database has been built in that separate
derived workspace. The importer adds Discogs release/source assertions to the
derived database; it does not edit either source dump. The staged JSONL is also
retained, so later imports can be repeated without rereading the 11+ GB XML.GZ.

The Masters JSONL is imported independently:

```powershell
python scripts/ingest_discogs_masters.py `
  --input 'artifacts\discogs-2026-12-01\jazz-masters.jsonl' `
  --snapshot-label 2026-12-01 `
  --db 'artifacts\atlas.sqlite3'
```

Master records are stored as source records with their own source locator and
snapshot label. Reimporting the same snapshot is idempotent; a later snapshot
adds another source assertion rather than overwriting the earlier one.

The manual workflow then runs `scripts/run_discogs_family_pipeline.py`. It
imports both staged JSONL files into the separate derived SQLite database and
writes `master-family-candidates.json` plus `family-pipeline-summary.json`.
It can run without a MusicBrainz database: in that case it reports Discogs
release/edition families without claiming track-to-recording identity. If
MusicBrainz recording rows are already present in the derived database, the
existing exact-match safeguards are used during Discogs import.

## Discogs Master family candidates

Each release's Discogs Master ID is stored in a many-to-many
`release_source_identifier` table, not as a globally unique release identifier.
That lets the same Master ID remain attached to every edition and preserves the
source URL and release locator.

After both JSONL imports, build a read-only family-candidate report:

```powershell
python scripts/audit_discogs_master_families.py `
  --db 'artifacts\atlas.sqlite3' `
  --output 'artifacts\discogs-2026-12-01\master-family-candidates.json'
```

The report compares release dates and tracklists across releases sharing a
Discogs Master ID. It includes Discogs' `main_release` claim and maps it to a
local release when available. That pointer is evidence, not automatic proof of
the original issue. The report never creates or verifies a `release_family`;
compilation, expanded-edition, and programme differences remain for review.

## Execution guardrails

- The workflow is manual-only and only runs when dispatched from `main`.
- It targets a Windows self-hosted runner carrying the explicit
  `atlas-dumps` label.
- Register this runner with the `atlas-dumps` label only; do not add the
  existing `musicbrainz-shadow` label, which would make a separate,
  broader MusicBrainz shadow workflow eligible to run on the same machine.
- These path allow-lists constrain this workflow's own file operations; they
  are not an operating-system sandbox. Before registering the runner, its
  Windows service account and filesystem permissions must be reviewed so the
  runner cannot read unrelated personal files. Do not run it under the normal
  everyday account if that account has broad access to E:.
- Before checkout, it verifies that the runner workspace is not on E: and is
  outside the approved dump folder. All derived files live under the checkout's
  `artifacts/` directory and are uploaded as a GitHub Actions artifact.
- It checks out trusted `main`, not pull-request code, and does not persist the
  checkout token in Git configuration.
- Both staging scripts hard-code one approved file each and write only to the
  checked-out workspace's `artifacts/` directory. They fail closed if the source
  path differs or the output overlaps the source folder.
- The scripts do not need the MusicBrainz partial archive and do not touch it.
- The workflow does not publish to the live website or change canonical
  recording identities. Its output is source-preserving staging data for
  subsequent ingestion and reconciliation.

The workflow is integrated into `main`. It cannot run until the official
GitHub self-hosted runner is installed and registered with the `atlas-dumps`
label. No runner has been installed or registered by this change.
