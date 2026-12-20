# The Jazz Discography: bulk-access research

Research snapshot: 2026-12-20

## Executive finding

No lawful, public, complete machine-readable dump of Tom Lord's *The Jazz Discography* (TJD) was located in this search. The primary source is a proprietary, continuously updated database. The practical next step is to ask Lord Music Reference directly whether it offers a licensed bulk export, institutional data licence, research API, or permission for a bounded project-specific export. Do not use leaked images, unauthorized CD-ROM copies, torrents, credential sharing, or scraping behind subscription controls.

## What exists

### 1. TJD Online: complete current resource, subscription access

The official site offers individual online subscriptions (currently listed at US $9.99/month or $150/year) and institutional subscriptions. Its current pricing page describes access to hundreds of thousands of releases. The database's help page reports 275,491 recording sessions, 1,584,460 musician entries, and 1,861,000 tune entries as of October 2026. It describes session-level leaders/groups, albums, personnel and instruments, session dates/locations, tunes, matrix numbers, and release/catalogue numbers.

- Official subscription/pricing: https://www.lordisco.com/pricing-ordering/single-user/
- Official database scope and fields: https://lordisco.com/tjd/help/introduction.html
- Official overview/history: https://www.lordisco.com/about-tjd/

No public bulk-download, CSV, SQL, JSON, or API offer was identified on the official pages reviewed. The online service is the best current reference but is not presently a documented bulk-data source.

### 2. CD-ROM editions: historical full database, availability uncertain

The official product page describes CD-ROM Version 21.0 as covering more than 430,000 releases and includes search/print features. It currently labels Version 21.0 and 18.0 sold out, while the page also says older Versions 19.0 and 20.0 may be available while supplies last. The official About page, however, says the CD-ROMs are sold out and no longer available. This is inconsistent, so confirm directly with the publisher before relying on availability.

- Official CD-ROM page: https://www.lordisco.com/product/the-jazz-discography-cd-rom/
- Official CD-ROM demo: https://www.lordisco.com/product/the-jazz-discography-cd-rom-free-demo/

The demo is explicitly limited to a random sample of 100 leaders; it is not a full dump and is not representative enough for bulk ingestion. Historical press reports describe the full work on CD-ROM, but do not establish that the files are currently downloadable or legally redistributable.

### 3. Printed 26-volume series and library holdings

TJD's own About page says it was first published in 26 sequential volumes from 1992 to 2001, while a Rutgers Institute of Jazz Studies guide describes the former print edition as 34 volumes. The exact count therefore varies across institutional descriptions and should be verified against the edition/catalogue in question. Open Library identifies a 1996 608-page volume and links to an Internet Archive record (jazzdiscogvol1100lord) with preview/borrow controls. That is evidence of at least one catalogued digitized edition, not evidence that the entire A–Z series is openly downloadable. Google Books also has at least Volume 21 indexed, but the record says “No eBook available” and exposes only limited book metadata/snippets rather than a downloadable text. The series is copyrighted; library lending/controlled digital access is different from a public data dump.

- Open Library record: https://openlibrary.org/books/OL12145104M/The_Jazz_Discography
- Google Books Volume 21 record: https://books.google.com/books/about/The_Jazz_Discography.html?id=NLwzAQAAIAAJ
- Rutgers Institute of Jazz Studies guide: https://libguides.rutgers.edu/c.php?g=1272424&p=9334747
- Rutgers database access description: https://www.libraries.rutgers.edu/databases/jazz_discography

Rutgers reports access for Rutgers community members and public use at an on-campus library workstation. Other academic libraries also subscribe. This may be a practical route for targeted research, but not a bulk export.

### 4. Published TJD extracts

A concrete example is the Clark Terry name discography PDF, explicitly described as an extract from TJD. It documents 902 sessions, 2,584 unique musicians, 3,403 tunes, personnel/instruments, session dates/locations, matrix numbers, and release details. This demonstrates that project-specific extracts have been published, but it is not the general database.

- Clark Terry extract: https://press.clarkterry.com/CT_Discography.pdf

Other artist-specific extracts may exist in biographies, estate/foundation sites, book supplements, or institutional collections. Search Wikipedia citations for such extracts and request permission/source context as appropriate.

\n### 5. TJD's free selected discography feature\n\nThe official site also advertises a free selected-discography feature after user registration/login. It returns leader/group release listings with record company, release code, title, and recording year. The same page explicitly says detailed musician names, recording location/date, and tunes recorded require a paid TJD Online subscription. This is a legitimate limited-access discovery source, but it is not a session-level dump and it does not solve our personnel/location gaps.\n\n- Official Free Selected Disco page: https://lordisco.com/tjd/Login?free=\n## Strong alternative: BRIAN-generated discographies

JazzDiscography.com publishes more than 400 leader entries created with the BRIAN discography application. Many include session listings plus indexes of compositions, issues, and musicians. This is not TJD, and coverage is distributed across individual discographers, but the public HTML is structured and can be a valuable source for targeted session-gap research.

- Public discography directory: https://jazzdiscography.com/
- BRIAN data exchange documentation: https://jazzdiscography.com/brian-documentation-introduction/data-exchange/

BRIAN supports per-session JSON export/import, but its own documentation identifies important limitations: one session per file; session personnel are applied to every song when imported (even when some musicians sat out); and release issues are omitted. Therefore any BRIAN export must retain session-level scope and must not be interpreted as track-specific personnel without separate evidence. The public site is a collection of contributor discographies, not a downloadable all-contributor data dump. Seek permission from individual compilers before bulk collection or redistribution.

## Other adjacent sources worth mining

- The Jazz Discography Project: artist-specific discographies for more than 60 musicians, as noted by Rutgers. https://www.jazzdiscography.com/
- George Scala / Free Jazz Research: specialist artist discographies, also listed by Rutgers.
- Mainspring Press Free Online Reference Library: McGill Library describes downloadable discographies by John Bolig, Dick Spottswood, Allan Sutton, William R. Bryant, George Blacker, Brian Rust, and others. It specifically identifies the complete sixth edition of Brian Rust's *Jazz and Ragtime Records (1897–1942)* as downloadable, but states that these materials are for personal, non-commercial use only. This is a substantial adjacent corpus for early jazz, though its licence does not automatically permit Atlas redistribution or commercial use. https://78records.wordpress.com/ (directory referenced by McGill: https://libraryguides.mcgill.ca/musicstreamingresources)
- Walter Bruyninckx's *70 Years of Recorded Jazz* and other historical printed discographies: Rutgers Institute of Jazz Studies lists extensive holdings. These are potential library research sources, not known open bulk datasets.

## Recommended action for the Atlas

1. Contact Lord Music Reference and ask about a licensed, machine-readable export or a bounded research licence. Ask specifically for schema/field documentation, stable session identifiers, update cadence, permitted derived facts, attribution, retention, and redistribution terms.
2. If no bulk licence is available, use authorized TJD Online access for targeted lookups generated by our field-level gap audit. Store only permitted factual assertions and precise citations/locators; do not automate access contrary to terms.
3. In parallel, prioritize public BRIAN discographies and published TJD extracts for albums/performers with the largest session metadata gaps. Treat every import as candidate evidence and keep session-level and track-level personnel distinct.
4. Continue the Wikipedia citation-discovery pass to identify which of these sources are repeatedly cited and which album pages point to original liner notes or archival records.
5. Evaluate the public Mainspring/BRI and IASA/Internet Archive collections as separately licensed source families; prioritize their metadata gaps and retain each item's usage restrictions.

## Licensing boundary

A book scan, CD image, or database file being technically accessible does not establish permission to bulk copy, extract, redistribute, or republish its contents. The Atlas should prefer licensed exports, openly licensed datasets, public-domain materials, and individually sourced factual assertions with provenance. Never attempt to bypass paywalls, access controls, or subscription terms.

## Additional high-value open-web alternative: Jazz Discography Project

The first Wikipedia reference-discovery batch (run 50582331113, December 20, 2026) queried ten album pages and captured 409 citation references plus 361 external links. The 30-day JSONL artifact is available from the [GitHub Actions run](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/50582331113). It is a research artifact, not a catalog import.



| Album page | Citation references |
|---|---:|
| Kind of Blue | 126 |
| A Love Supreme | 68 |
| The Shape of Jazz to Come | 39 |
| Time Out | 34 |
| Giant Steps | 32 |
| Mingus Ah Um | 29 |
| Blue Train | 25 |
| Saxophone Colossus | 24 |
| Somethin' Else | 17 |
| Moanin' | 15 |

The batch did not find citations to Tom Lord/TJD or the BRIAN-generated JazzDiscography.com site. It did find two citations to the separate **Jazz Discography Project** at https://www.jazzdisco.org/:
- *Blue Train* cites the John Coltrane album index.
- *Moanin'* cites the Blue Note 4000-series catalog.

This is a particularly promising source family. The site's John Coltrane session index and Blue Note catalog pages expose session dates and locations, personnel with instruments, tune titles, take/matrix numbers, release/catalogue identifiers, and alternate-take/reissue relationships. For example, its Blue Note BLP 4003 entry for *Moanin'* identifies the Van Gelder Studio session, personnel, take numbers, tunes, and subsequent issue numbers. See https://www.jazzdisco.org/blue-note-records/catalog-4000-series/ and https://www.jazzdisco.org/john-coltrane/discography/.

The home page lists dozens of artist discographies plus label catalogs (including Blue Note, Prestige, Riverside, Verve, and others). Jazz Studies Online also distinguishes this Jazz Discography Project from the separate BRIAN-based site at jazzdiscography.com. Do not conflate the two source families.

### Licensing caveat

The Jazz Discography Project home page explicitly grants permission to copy, distribute, and modify the document under GNU Free Documentation License 1.3 or later, but its footer also says “All rights reserved.” Before bulk harvesting or incorporating its content into the Atlas, clarify with the maintainers whether the GFDL notice applies to all artist/label pages and what attribution, share-alike, and database-rights conditions they expect. The site identifies its maintainers and provides a contribution email on its home page. Until clarified, use it for targeted research and retain source URLs/locators; do not assume the license automatically covers every page or every embedded asset.

### First-batch source mix

The most frequent external hosts in the ten-page sample included web.archive.org, archive.org, books.google.com, WorldRadioHistory, Rolling Stone, Billboard, AllMusic, NPR, All About Jazz, Jazzwise, the Library of Congress, and Jazzdisco.org. Particularly useful leads were:
- historical trade press scans (Cash Box, Billboard, Record Mirror) preserved by WorldRadioHistory;
- institutional material from the Library of Congress and Smithsonian;
- specialist books such as *The John Coltrane Reference* and Lewis Porter's *John Coltrane: His Life and Music*;
- label/reissue sources and liner-note material;
- Jazzdisco.org's artist/session and label catalog indexes.

These references are not all equally useful: album reviews and retrospective essays generally support reception/history, while trade-paper release notices, label catalogs, liner notes, and specialist session discographies are stronger leads for recording/release facts. The next batch should be chosen by missing field and source type, not simply by album popularity.


## New candidate: Vinyl Standard open JSON data

Research checked 2026-12-20:
- Open-data documentation: https://vinylstandard.com/open-data.html
- Machine-readable catalog index: https://vinylstandard.com/data/index.json
- Bulk album JSON: https://vinylstandard.com/data/albums.json
- Fact-checking/methodology: https://vinylstandard.com/how-we-review.html

This is a promising structured source for session-level gap filling. The site documents reviewed albums with recording/session date, studio, release year, label, catalogue number, tracklist, and contributor roles/instruments; it also exposes musician and label indexes and Discogs master identifiers. The open-data landing page reports 1,480 albums, 2,350 musicians, 9,310 session credits, and 194 labels (updated 2026-12-15). The bulk JSON endpoint currently identifies 1,424 album records, so counts are not perfectly synchronized; ingest code must trust actual payload counts and record retrieval time rather than hard-code the headline.

The coverage is a curated set of reviewed albums, not a comprehensive discography. It spans reviewed albums from 1949–2025. The site says the open JSON is generated from review pages, and its fact-checking page describes a documented source-checking process. It also discloses AI-assisted research/drafting with editorial review. This should be treated as a useful secondary research source, not a universal authority.

**License status: unresolved.** The site describes the JSON as "free static JSON" with open CORS, but the pages reviewed do not state an explicit open-content license or grant of redistribution rights. "Free" and machine-readable do not automatically mean public-domain or open-license. Do not bulk copy the dataset into the public repository or catalog until the publisher confirms permitted use, attribution, and redistribution terms. A future adapter can be built behind a license/permission gate; until then use its pages as targeted research leads and cite source URLs.

A notable example in the bulk JSON is *2 Guitars* (Kenny Burrell/Jimmy Raney): it records a 1957-03-05 session at Van Gelder Studio in Hackensack, a release catalogue number PRLP 7119, a tracklist, and contributor/instrument entries. That is the exact kind of album-page batch enrichment we want, but its session facts still need matching and independent evidence review before promotion.

## Source terms and integration decision

| Resource | What it contributes | Current integration decision |
|---|---|---|
| Wikipedia citations | Discovery of liner notes, specialist books, archives, label pages and trade press | Already automated as research-only JSONL; next stage resolves cited sources into field-specific candidates |
| Jazz Discography Project (jazzdisco.org) | Artist/session and label catalogs; dates, venues, personnel/instruments, takes, matrix/release references | Strong candidate. Its pages display GFDL 1.3-or-later permission text, but also an "All rights reserved" footer. Clarify scope and attribution/share-alike requirements with maintainers before bulk replication |
| Vinyl Standard | Machine-readable album/session/personnel JSON | Strong candidate. Explicit reuse/redistribution license not found; ask publisher before copying bulk data |
| The Jazz Discography (Tom Lord) | Very large sessionography with dates, locations, personnel/instruments, tunes, matrix and issue numbers | Seek licensed export or project-specific permission directly from Lord Music Reference; no lawful public full dump found |
| Clark Terry Tom Lord extract | A real artist-level TJD extract with sessions, personnel, instruments, matrices and releases | Useful example of authorized-looking artist extract; confirm reuse terms for any data integration |
| WorldRadioHistory / historical trade press | Contemporary release notices, advertisements, label information and dated evidence | Use individual scans/pages as citations and evidence locators; observe source rights and avoid redistributing scans |
| Library of Congress / Smithsonian | Institutional catalogues, archives, oral histories and collections | Prefer as corroborating sources for provenance and historical facts |

### Direct outreach questions

For Lord Music Reference:
1. Is a machine-readable export (CSV, TSV, XML, JSON, SQLite, or per-leader text) available for research/noncommercial use?
2. Is there a project license for a limited jazz subset, selected leaders, or missing-recording queries?
3. May we store normalized facts with field-level attribution and links, without redistributing the original database?
4. Are older CD-ROM versions 19/20 still obtainable, and what are their export/printing restrictions?

For Jazz Discography Project:
1. Does the GFDL notice apply to all artist and label discography pages, not only the homepage/document?
2. Does the team permit automated, rate-limited retrieval and reuse of normalized facts in a public research catalog under GFDL attribution/share-alike terms?
3. Are there preferred citation, contributor credit, or update notification conventions?

For Vinyl Standard:
1. What license governs the open JSON datasets and the underlying review-page facts?
2. May the Atlas fetch the JSON, normalize session/release/personnel facts, and publish source-attributed assertions?
3. Are attribution, update, or noncommercial-use conditions required?

No bulk source import should proceed until these reuse questions are resolved. Source discovery and one-off factual verification can continue meanwhile.


### Vinyl Standard's disclosed source hierarchy is unusually useful

Its "How the Reviews Are Checked" page states that:
- session dates, studios, personnel and matrix numbers are primarily checked against Jazz Discography Project (jazzdisco.org);
- album release title, track order and critical context are checked against Wikipedia;
- label credits, catalogue numbers, producers and engineers are checked against original-pressing Discogs entries;
- pressing details are checked against LondonJazzCollector;
- jacket/liner notes are used when physically consulted, but checked against session listings;
- multi-session albums identify which musicians played on which tracks;
- disagreements are stated rather than silently resolved, and unconfirmed names are omitted.

This is a valuable field-specific research map, not merely an additional source. It gives us a concrete route for investigating missing session data and suggests a high-yield follow-up: compare Vinyl Standard's cited Jazzdisco/Discogs/Wikipedia evidence for albums that overlap our recording gaps. Its page also reports a 2026 audit and explicitly says it is one editor with AI-assisted research/drafting, so the Atlas should independently verify every imported assertion rather than inheriting the review's conclusions as unquestioned facts.

The site's venues index currently lists 40 rooms and 781 reviewed records, including 106 records attributed to Van Gelder Studio (Hackensack) and 249 to Van Gelder Studio (Englewood Cliffs). This is a useful venue discovery index, but not a complete studio sessionography.

Reference: https://vinylstandard.com/how-we-review.html
Reference: https://vinylstandard.com/venues.html
