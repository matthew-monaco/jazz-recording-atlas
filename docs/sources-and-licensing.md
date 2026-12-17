# Sources and licensing

The Atlas needs broad bulk catalogs plus specialist discographies and primary references. No single source is complete for track-level jazz personnel or original release chronology.

## Candidate source strategy

- **MusicBrainz:** broad structured coverage, relationships, works, recordings, releases, artist credits, and identifiers. Its core database is offered under CC0; supplementary datasets and services can have separate terms. Prefer official database exports for bulk ingestion. API lookups should be selective, cached, and rate-limited.
- **Discogs:** its monthly XML data dumps are published under CC0 1.0 (the Terms of Service point to the dump landing page for the dump-specific license). They include release metadata, artist credits, track listings, labels, formats, and identifiers. Use the bulk dump rather than the API for persistent catalog ingestion; exclude images, marketplace information, and user/community data. The API has separate CC0 and restricted-data rules, including a six-hour freshness limit for API content.
- **Wikidata:** structured data is CC0. Use targeted SPARQL enrichment keyed by existing MusicBrainz artist identifiers rather than the very large full dump. Retain item IDs, date precision, source assertions, and conflicting claims; never silently overwrite existing dates. Wikidata is not a substitute for specialist sessionography.
- **Jazz Trio Database (JTD):** MIT-licensed metadata for 1,294 straight-ahead piano-trio recordings, with MusicBrainz recording IDs, recording years, and pianist/bassist/drummer names. Import metadata only and cite Cheston et al. (2024), DOI 10.5334/tismir.186. The separately restricted audio files and YouTube links are not imported. This is a high-confidence subset source, not a comprehensive jazz discography.
- **Specialist discographies and institutional archives:** essential for session-level personnel, matrix/session context, and historical recordings. Evaluate the Discography of American Historical Recordings (UCSB), institutional collections, and documented artist discographies.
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
