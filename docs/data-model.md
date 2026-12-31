# Data model

The relational schema is in ../data/schema.sql. It is normalized so that new metadata can be added without artist-specific columns.

| Entity | Meaning |
|---|---|
| Person and alias | Musician, writer, contributor, canonical and alternate names |
| Musical group | Named ensemble or session group, distinct from a person |
| Group membership | Source-backed, optionally time-bounded membership and instrument/role |
| Recording artist credit | Name credited on a recording, typed as person, group, or unresolved |
| Release artist credit | Album/release-level artist credit, separate from recording credits |
| Instrument | Controlled instrument vocabulary |
| Musical work | Composition independent of any performance |
| Work credit | Composer, lyricist, arranger, librettist, translator |
| Recording | One unique captured performance |
| Recording credit | Individual leader, sideman, and other recording-level personnel only |
| Credit instrument | One or more instruments for a performer on a recording |
| Release and release track | Every album/single/reissue appearance |
| Source assertion | Source-backed claim about an entity field |
| External identifier | Globally unique entity IDs such as MusicBrainz and Discogs release IDs |\n| Release source identifier | Source-scoped IDs that can legitimately identify multiple releases, such as a Discogs Master ID |
| Merge decision | Auditable and reversible identity resolution |
| Spotify match | Optional track match and confidence metadata |

## People and credits

A person has canonical name and optional birth/death dates with precision. The display layer can render Name (YYYY–YYYY), instrument while retaining structured dates. Credits are recording-specific, so personnel can differ between tracks on one album. One credit can carry multiple instruments. A recording's artist credit is not proof of who performed; it is stored separately from personnel. A band name is a musical group, never a person. Group memberships are separate, time-bounded evidence and are not automatically copied onto every recording in the group's discography.

## Works and writers

Composer and lyricist credits belong to the musical work, not automatically to every recording. Recording-specific arrangements can be represented separately.

## Dates

Dates use ISO-like strings plus precision (year, month, day, unknown). Confidence and source assertions preserve why a date is believed. Recording date and earliest known release date are independent. Release appearances remain queryable so earliest date can be recalculated as evidence improves.

Discogs Master IDs are stored in `release_source_identifier`, a many-to-many
source-evidence table. A single Master ID can be associated with multiple
release editions, and one release can retain more than one source assertion if
catalogue evidence conflicts. They are candidate album-family evidence only;
they do not create or verify `release_family` membership by themselves.

The Discogs Masters dump is retained separately in
`discogs_master_source_record`, including its `main_release` pointer, title,
year, artist credits, genres, styles, source URL, and snapshot locator. Multiple
monthly snapshots can coexist. A mapped `main_release` pointer is a Discogs
claim to review, not automatic proof that the release is the original issue.

## Extending the schema

Add rows, controlled vocabularies, and migrations rather than artist-specific columns. New source types, identifiers, roles, instruments, genres, and review states should be documented. Never delete raw source evidence when canonical entities are merged.

## Artist credits versus performers

MusicBrainz recording artist credits are preserved in `recording_artist_credit`. Their MusicBrainz entity type determines whether the credited entity is a person or group; if the type is unavailable, the credit remains unresolved rather than being guessed. Album/release artist credits belong in `release_artist_credit`. Only individually sourced session personnel belong in `recording_credit`, with instrument assignments. This prevents a name such as “Bill Evans Trio” from appearing as one performer or from being mistaken for three named musicians without session evidence.


## Original albums and later-edition families

A release is a particular physical/digital edition; it is not the conceptual album family. `release_family` identifies the family and pins its exact original release. `release_family_member` explicitly connects later releases to that family, records edition type, and retains the source URL/locator and review status. These links are never inferred from matching titles alone.

The public album view uses a family only when both the family and its membership are verified. The original release's track order is preserved exactly. Additional tracks are recordings present on verified later editions but absent from the original programme, shown after the original tracks with a green availability tag derived from the specific later release date and format. A recording that appears on several editions remains one recording and can have several release appearances. A different take is a different recording identity, even when it realizes the same musical work. Tracks without a verified recording identity or verified edition relationship are not shown as bonus tracks.

Existing releases without family research continue to display as standalone release pages. This makes the extension backward-compatible: no existing release or recording data needs to be rebuilt or reclassified just to adopt the new model.

Curated family relationships are ingested with `scripts/import_release_families.py --manifest PATH --db data/atlas.sqlite3`. The importer is idempotent and validates that every referenced release and source exists. Verified membership requires a source ID, URL, and precise locator. A family cannot be verified until its original programme is explicitly marked verified and the original release is a verified family member. The public exporter additionally refuses to treat an original programme as complete if any original release-track row lacks a linked recording identity.

Each later edition has its own `tracklist_status` (`verified`, `candidate`, `incomplete`, or `disputed`). A verified release-family member must have a verified complete tracklist plus a source ID, URL, and precise locator. The original release has the parallel `original_tracklist_status`; both original and later edition tracklists must be verified before bonus-track comparisons are published.
