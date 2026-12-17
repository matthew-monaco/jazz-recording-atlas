# Sources and licensing

The Atlas needs broad bulk catalogs plus specialist discographies and primary references. No single source is complete for track-level jazz personnel or original release chronology.

## Candidate source strategy

- **MusicBrainz:** broad structured coverage, relationships, works, recordings, releases, artist credits, and identifiers. Its core database is offered under CC0; supplementary datasets and services can have separate terms. Prefer official database exports for bulk ingestion. API lookups should be selective, cached, and rate-limited.
- **Wikidata:** structured data is CC0 and full JSON/RDF dumps are published regularly. The complete JSON dump is very large, so the Atlas uses targeted SPARQL enrichment keyed by MusicBrainz artist identifiers already in its staging catalog rather than downloading the entire global dump. This is useful for identity links and biographical dates, not complete jazz sessionography. Wikidata values remain claims with item links and precision metadata; conflicts never silently overwrite existing dates.
- **Discogs:** useful release-level coverage, labels, catalog numbers, formats, and track listings. Its data dumps are subject to a separate dump license; the general site terms restrict reuse of site content and derivatives. Do not import or redistribute Discogs-derived data until the exact dump license and obligations are reviewed and met.
- **UCSB Discography of American Historical Recordings (DAHR):** valuable for early American commercial recordings, matrix numbers, and historical session context. Its records draw on a mixture of archival research and licensed published discographies. Treat it as a research/reference source unless UCSB's bulk-data reuse terms are confirmed.
- **Vinyl Standard Open Data:** publishes static JSON with reviewed albums, session dates, tracks, personnel, and instruments. Its current coverage is a small curated selection, not a comprehensive jazz catalog. Do not redistribute its data until an explicit dataset license is confirmed.
- **Specialist discographies and institutional archives:** essential for session-level personnel, matrix/session context, and historical recordings. Prefer documented open datasets and explicit reuse permissions.
- **Primary sources:** original labels, session logs, contemporary trade publications, liner notes, and archival catalogs should be preferred when resolving conflicts.

Commercial or access-restricted discographies may guide research but must not be scraped, copied, or redistributed without permission. Public visibility does not mean free republication.

## Evidence policy

For every imported claim, retain source name, source identifier or URL, locator when available, retrieval date, and confidence. Distinguish directly documented, inferred, and disputed claims.

## Redistribution and attribution

The repository's MIT license covers project code only. It does not cover third-party metadata or database extracts, album artwork, photographs, liner-note scans, logos, sound recordings, audio previews, or Spotify assets. Check each source's exact license and terms before publishing. Keep source-specific notices with exports. Do not include copyrighted artwork or audio without a clear legal basis.

## Import order

1. Establish source inventory and terms register.
2. Load permitted bulk datasets into staging.
3. Normalize names, titles, dates, and identifiers.
4. Generate candidate matches across sources.
5. Review identity and personnel conflicts.
6. Export only data permitted for public redistribution, with provenance.
