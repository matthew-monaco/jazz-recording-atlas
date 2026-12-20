# The Jazz Discography: bulk-access research

Research snapshot: 2026-12-20

## Executive finding

No lawful, public, complete machine-readable dump of Tom Lord's *The Jazz Discography* (TJD) was located in this search. The primary source is a proprietary, continuously updated database. The practical next step is to ask Lord Music Reference directly whether it offers a licensed bulk export, institutional data licence, research API, or permission for a bounded project-specific export. Do not use leaked images, unauthorized CD-ROM copies, torrents, credential sharing, or scraping behind subscription controls.

## What exists

### 1. TJD Online: complete current resource, subscription access

The official site offers individual online subscriptions (currently listed at US $9.99/month or $150/year) and institutional subscriptions. Its current pricing page describes access to hundreds of thousands of releases. The database's help page describes session-level leaders/groups, albums, personnel and instruments, session dates/locations, tunes, matrix numbers, and release/catalogue numbers.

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

TJD's own About page says it was first published in 26 sequential volumes from 1992 to 2001, while a Rutgers Institute of Jazz Studies guide describes the former print edition as 34 volumes. The exact count therefore varies across institutional descriptions and should be verified against the edition/catalogue in question. Open Library identifies a 1996 608-page volume and links to an Internet Archive record (jazzdiscogvol1100lord) with preview/borrow controls. That is evidence of at least one catalogued digitized edition, not evidence that the entire A–Z series is openly downloadable. The series is copyrighted; library lending/controlled digital access is different from a public data dump.

- Open Library record: https://openlibrary.org/books/OL12145104M/The_Jazz_Discography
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
- Mainspring Press Free Online Reference Library: its current landing page says the downloads are for personal, non-commercial use and prohibits AI extraction, while a separate 2025/2026 article says the data in Brian Rust's sixth-edition *Jazz and Ragtime Records (1897–1942)* are public domain and may be copied, revised, incorporated into other works, and AI-harvested, subject to a restriction on republishing/selling the complete work in its present form and use of Brian Rust's name. The PDF notice and publisher statements therefore conflict. We have not ingested this PDF; seek written clarification of the operative terms before extraction. The publisher also warns that the sixth edition contains speculative personnel claims and demonstrable errors. https://mainspringpress.org/mainspring-press-free-online-discographies/ ; https://mainspringpress.org/category/jazz-on-78-rpm-records/ ; McGill discovery guide: https://libraryguides.mcgill.ca/musicstreamingresources
- Walter Bruyninckx's *70 Years of Recorded Jazz* and other historical printed discographies: Rutgers Institute of Jazz Studies lists extensive holdings. These are potential library research sources, not known open bulk datasets.

## Recommended action for the Atlas

1. Contact Lord Music Reference and ask about a licensed, machine-readable export or a bounded research licence. Ask specifically for schema/field documentation, stable session identifiers, update cadence, permitted derived facts, attribution, retention, and redistribution terms.
2. If no bulk licence is available, use authorized TJD Online access for targeted lookups generated by our field-level gap audit. Store only permitted factual assertions and precise citations/locators; do not automate access contrary to terms.
3. In parallel, prioritize public BRIAN discographies and published TJD extracts for albums/performers with the largest session metadata gaps. Treat every import as candidate evidence and keep session-level and track-level personnel distinct.
4. Continue the Wikipedia citation-discovery pass to identify which of these sources are repeatedly cited and which album pages point to original liner notes or archival records.
5. Evaluate the public Mainspring/BRI and IASA/Internet Archive collections as separately licensed source families; prioritize their metadata gaps and retain each item's usage restrictions.

## Licensing boundary

A book scan, CD image, or database file being technically accessible does not establish permission to bulk copy, extract, redistribute, or republish its contents. The Atlas should prefer licensed exports, openly licensed datasets, public-domain materials, and individually sourced factual assertions with provenance. Never attempt to bypass paywalls, access controls, or subscription terms.
## Updated search findings (December 2026)

TJD's current home page reports 58,121 leaders, 276,363 recording sessions, 1,588,985 musician entries, 1,868,497 tune entries, and 457,420 record releases. The help page describes session dates/locations, personnel/instruments, tunes, matrix numbers, and release numbers. This confirms its unusually high value for the Atlas's missing session fields.

- The official product page still advertises older CD-ROM Versions 19.0 (2018) and 20.0 (2019) as available while supplies last, but the official About page says CD-ROMs are completely sold out. Treat this as stale/inconsistent product copy; ask Lord Music Reference directly. https://www.lordisco.com/product/the-jazz-discography-cd-rom/ ; https://www.lordisco.com/about-tjd/
- The free CD-ROM demo is explicitly limited to a random sample of 100 leaders; it is not a full dump. https://www.lordisco.com/product/the-jazz-discography-cd-rom-free-demo/
- The Rutgers Institute of Jazz Studies confirms TJD Online access for Rutgers affiliates and public use at an on-campus workstation. Rutgers describes the database as restricted, updated daily, and searchable by leader, sideman, date, song, and label. This is a lawful targeted-research route, not bulk access. https://libguides.rutgers.edu/c.php?g=1272424&p=9334742 ; https://www.libraries.rutgers.edu/databases/jazz_discography
- The official site advertises a free selected-discography feature after registration, but its detailed session data remain behind TJD Online subscription access. Treat it as a limited index, not a dump. https://lordisco.com/tjd/Login?free=
- The Open Library record for the 1992/1996 print edition links to one Internet Archive volume (jazzdiscogvol1100lord), not a complete 26-volume dataset. It is catalog/controlled-borrow evidence, not a public bulk export. https://openlibrary.org/books/OL12145104M/The_Jazz_Discography
- The Clark Terry name discography is a substantial published extract prepared by Tom Lord: 902 sessions, 2,584 unique musicians, and 3,403 unique tunes, with dates, locations, personnel/instruments, matrix numbers, and releases. It remains artist-specific. https://press.clarkterry.com/CT_Discography.pdf

**Bottom line:** no complete, lawful, publicly downloadable TJD data dump or documented API/export was found. The best path is a licensed export/research agreement with Lord Music Reference, or targeted authorized use through a subscribing library. The public BRIAN report corpus is the most practical immediate session-level integration target; its per-report bibliography/source notes also help trace original evidence.