# Metadata ingestion architecture

## Why this changes

The atlas is a recording/performance catalogue, not an album search page. Its ingestion system must resolve a recording once, reuse its stable MusicBrainz ID, and attach release appearances, works, credits, session evidence, and external identifiers to that identity. Repeating name searches or broad artist-discography crawls for every track is wasteful and creates avoidable ambiguity.

## 1. MusicBrainz: use one rich release lookup for the album

When the manifest already contains a verified release MBID, fetch that release once with the required includes:

`recordings+media+labels+artist-credits+recording-level-rels+work-rels+work-level-rels+artist-rels`

The returned release contains the media/tracklist and embedded recording objects. The relationship includes expose track-level recording relationships and links to works. Use those embedded objects for all tracks on the album. Do not then perform a second recording lookup for every track.

The pilot builder follows this rule. It makes an additional recording lookup only for the specifically documented *Moanin'* title-track identity conflict, where linked release history is needed to decide whether to retain the external identity.

References:
- [MusicBrainz API lookup includes and relationship includes](https://musicbrainz.org/doc/MusicBrainz_API#Lookups)
- [MusicBrainz community example: one release lookup with recording/work relationships](https://community.metabrainz.org/t/looking-for-api-call-providing-writer-composer-cover-recording-details/478652)

## 2. Pilot release history: browse by known recording ID

For the 25-track pilot, query the direct relationship:

`/ws/2/release?recording=<recording-mbid>&inc=recordings+media+labels+artist-credits`

This is a browse operation against a known MBID, not a title search. Page through results using the number of releases actually returned as the next offset. Deduplicate release MBIDs before importing them. Import only release-track appearances whose recording IDs already exist in the pilot.

Do not crawl up to 100 releases for each of 30 credited performers to discover appearances for 25 known recordings. That broad artist crawl was removed from the pilot path.

The MusicBrainz API documents `recording` as a valid linked entity for browsing releases, with a maximum page size of 100 and offset-based paging:
https://musicbrainz.org/doc/MusicBrainz_API#Browse

## 3. Catalogue-scale ingestion: stream the official JSON dumps

For the existing catalogue and ongoing high-volume ingestion, the bulk JSON dumps are the correct backbone. MusicBrainz publishes separate `tar.xz` archives for entity types, with one JSON object per line. The release archive is the important source for release appearances: most recordings are embedded under their release tracks, while the standalone recording archive contains only standalone recordings.

Build a compact local SQLite reference index by streaming the archives (do not extract the multi-GB release JSONL into memory):

- **release**: release MBID, title, date, country, status, release group, labels, formats, artist credits.
- **embedded recording / track**: recording MBID, recording title, track title, duration, medium, disc/track positions, recording artist credits, recording-level relationships.
- **work**: work MBID, title, recording-to-work links, composer/lyricist and other work-artist relationships.
- **artist / label / release-group**: canonical names, aliases, artist credits, life dates where supplied, release-group first-release dates and types.

Join by MBID, never by title alone. Preserve the dump timestamp, schema sequence, replication sequence, and source attribution alongside the local index. Verify archive checksums/signatures where available. MusicBrainz documents that work relationships linked to recordings/releases require the work dump; it also documents that the release dump can be several GB, so processing must be streaming.

References:
- [MusicBrainz JSON data dumps](https://musicbrainz.org/doc/Development/JSON_Data_Dumps)
- [MetaBrainz dataset formats, schedules, and licences](https://metabrainz.org/datasets/postgres-dumps)
- [mbforge: streamed JSON dump import, local SQLite index, incremental sync and prune](https://github.com/zephyraoss/mbforge)
- [WXYC cache: resumable dump import and filtered local index](https://github.com/WXYC/musicbrainz-cache)

The PostgreSQL relational dumps are intended to be imported into PostgreSQL; the official documentation recommends MusicBrainz Docker for that route. For this SQLite-backed site, the JSONL route is the more natural fit.

## 4. Keep the local index current

Use the full JSON snapshot as the baseline, then apply MusicBrainz Live Data Feed packets incrementally. The full exports are published twice weekly; the Live Data Feed supports hourly synchronization. Record the last applied replication sequence and commit each packet and its sequence marker transactionally.

The incremental JSON entity dumps do not convey all deletions and merges. The replication/prune path must also process deletion and merge information, maintaining redirects from old MBIDs to surviving MBIDs. Do not silently leave stale identifiers in the local cache.

Reference implementation pattern: [mbforge sync and prune](https://github.com/zephyraoss/mbforge).

## 5. Wikidata and cross-source identity

Use MusicBrainz artist MBIDs to reconcile to Wikidata QIDs (MusicBrainz ID is Wikidata property P434). Batch known MBIDs into a single SPARQL `VALUES` query rather than querying one person at a time. Retrieve birth/death dates and retain the QID, precision, qualifiers, and source URL. Missing or ambiguous mappings remain unresolved; do not guess from names.

[LinkedMusic Data Lake](https://github.com/DDMAL/linkedmusic-datalake) demonstrates a mature pattern for reconciling heterogeneous music datasets through Wikidata and retaining separate ingestion/conversion stages.

## 6. Jazz session dates and personnel are a separate evidence layer

MusicBrainz relationships are useful when present, but they are not a complete sessionography. For jazz personnel and track/session dates, prioritize:
- original label/artist estate material and liner notes;
- session-specific discographies such as Jazzdisco;
- studio/engineer archives such as Rudy Van Gelder's session records;
- authoritative library/catalogue records where relevant.

A session roster must be mapped to the tracks recorded in that session. Preserve track-specific exceptions and distinguish musicians from producer, engineer, arranger, and other technical credits. If the source only provides an album-wide roster, do not silently present it as track-specific.

## 7. Provenance, checkpoints, and failure isolation

- Keep every field as a source-backed assertion: source ID, URL, locator, source revision/timestamp, confidence, and status.
- Separate recording identity from release-track appearance. A reissue is another appearance, not a new performance; a different take/live performance is not the same recording merely because title and duration are similar.
- Make each batch idempotent and resumable. Commit after each album or bounded recording batch.
- Cache raw source responses or dump snapshots by immutable identifier; do not refetch unchanged entities.
- Use explicit request timeouts, bounded retries, and a hard job timeout. A missing optional source must not block unrelated fields.
- Keep the existing production catalogue and archive untouched until the pilot's exported data and metadata coverage have been reviewed.

## 8. Scope decision

The pilot uses the targeted MBID-based API path because it starts with only four verified releases and 25 recording IDs. The catalogue-scale path should use the official JSON dumps plus incremental replication; it should not expand the pilot into a full MusicBrainz mirror download just to enrich 25 rows. The same normalized local index and MBID-based joins should serve both paths so the pilot code is not a dead end.
