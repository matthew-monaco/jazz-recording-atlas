# Scoped local dump staging

The local-dump workflow is intentionally narrower than a general self-hosted
runner. It does not inventory or scan the E: drive.

## Approved Discogs input

The only file this stage opens is:

`E:\MusicBrainzShadow\discogs-dumps\2026-12-01\discogs_20261201_releases.xml.gz`

The parser streams that one compressed XML file and retains Jazz release records,
including the track-level artist credits, labels, catalogue numbers, master IDs,
release identifiers, and track positions embedded in the releases dump.

It does not open the sibling artists, labels, or masters dumps. Those can be
integrated in later, separately scoped stages if they prove useful. It does not
enumerate the source directory or inspect any other path on E:.

## Derived output

The JSONL staging output and run summary are written separately:

- `E:\MusicBrainzShadow\atlas-derived\discogs-2026-12-01\jazz-releases.jsonl`
- `E:\MusicBrainzShadow\atlas-derived\discogs-2026-12-01\stage-summary.json`

The source dump is opened read-only. Temporary and final output files are created
only in the derived-data directory. No source file is renamed, moved, truncated,
or deleted. A failed parse removes only the temporary derived output.

## Reusing the staged data

The importer can consume the staged JSONL directly, so the large compressed XML
does not need to be decompressed and parsed again for every database build:

```powershell
python scripts/ingest_discogs.py `
  --input 'E:\MusicBrainzShadow\atlas-derived\discogs-2026-12-01\jazz-releases.jsonl' `
  --input-format jsonl `
  --db 'E:\MusicBrainzShadow\atlas-derived\atlas.sqlite3'
```

Run this only after the MusicBrainz database has been built in that separate
derived workspace. The importer adds Discogs release/source assertions to the
derived database; it does not edit either source dump. The staged JSONL is also
retained, so later imports can be repeated without rereading the 11+ GB XML.GZ.

## Discogs Master family candidates

Each release's Discogs Master ID is stored in a many-to-many
`release_source_identifier` table, not as a globally unique release identifier.
That lets the same Master ID remain attached to every edition and preserves the
source URL and release locator. It also permits conflicting source claims to be
retained without overwriting them.

After the staged JSONL has been imported, build a read-only family-candidate
report:

```powershell
python scripts/audit_discogs_master_families.py `
  --db 'E:\\MusicBrainzShadow\\atlas-derived\\atlas.sqlite3' `
  --output 'E:\\MusicBrainzShadow\\atlas-derived\\discogs-2026-12-01\\master-family-candidates.json'
```

The report compares release dates and tracklists across releases sharing a
Discogs Master ID. It suggests a date-based earliest-edition lead but does not
treat that as proof of the original issue. It never creates or verifies a
`release_family`; compilation, expanded-edition, and programme differences
remain for review.

## Execution guardrails

- The workflow is manual-only and only runs when dispatched from `main`.
- It targets a Windows self-hosted runner carrying the explicit
  `atlas-dumps` label.
- It checks out trusted `main`, not pull-request code, and does not persist the
  checkout token in Git configuration.
- The Python stage hard-codes the one approved source file and separate output
  directory. It fails closed if the source path differs or the output overlaps
  the source folder.
- The stage does not need the MusicBrainz partial archive and does not touch it.
- It does not publish to the live website or change canonical recording
  identities. Its output is source-preserving staging data for subsequent
  ingestion and reconciliation.

The workflow is prepared in the reconciliation pull request. It cannot run until
that code is integrated into `main` and the user explicitly installs/registers
the official GitHub runner with the `atlas-dumps` label. No runner has been
installed or registered by this change.
