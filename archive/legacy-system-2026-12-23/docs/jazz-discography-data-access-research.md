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

## December 2026 access re-check

The official TJD help page now reports (October 2026) 57,923 leaders, 275,491 sessions, 1,584,460 musician entries, and 1,861,000 tune entries; the home page reports (December 2026) 58,121 leaders, 276,363 sessions, 1,588,985 musician entries, 1,868,497 tune entries, and 457,420 record releases. TJD's documented fields remain unusually well aligned with our session gaps: date, location, personnel/instruments, tunes, matrix numbers, and release numbers. https://lordisco.com/tjd/help/introduction.html ; https://www.lordisco.com/

The current CD-ROM product page says versions 19.0 (2018) and 20.0 (2019) may still be available while supplies last, but the About page says the CD-ROMs are completely sold out. The downloadable demo is only a random sample of 100 leaders. No public database export/API or full dump was found. https://www.lordisco.com/product/the-jazz-discography-cd-rom/ ; https://www.lordisco.com/about-tjd/ ; https://www.lordisco.com/product/the-jazz-discography-cd-rom-free-demo/

Rutgers University Libraries lists TJD as restricted subscription access and states that Rutgers community members and public visitors at an on-campus workstation can use it. This is the strongest nearby institutional route for authorized targeted research in New Jersey; it is not a bulk-data licence. https://www.libraries.rutgers.edu/databases/jazz_discography ; https://libguides.rutgers.edu/c.php?g=1272424&p=9334742

The official site offers a free selected-discography feature after registration, but the detailed session data remain subscription-only. A published Clark Terry extract by Tom Lord is a strong example of a project-specific export: 902 sessions, 2,584 unique musicians, and 3,403 unique tunes, with personnel, instruments, locations, dates, matrix numbers, and releases. https://lordisco.com/tjd/Login?free= ; https://press.clarkterry.com/CT_Discography.pdf

**Current conclusion:** no complete lawful public TJD dump or documented machine-readable export was found. Ask Lord Music Reference for a licensed export/research agreement; otherwise use Rutgers or another subscribing library for targeted gap-driven research. Public BRIAN reports are the immediate automation target, and their individual source lists should guide the next round of primary-source discovery.
## Additional candidates and rights gates

### Vinyl Standard open JSON

Vinyl Standard publishes static JSON for curated reviewed albums, musicians, and labels. It includes session date/studio, label/catalogue number, tracklist, personnel/instruments, and Discogs master identifiers. Its own fact-checking page states that session details come primarily from Jazz Discography Project (jazzdisco.org), release titles/track order from Wikipedia, label credits/catalogue numbers/producers/engineers from original-pressing Discogs entries, and pressing details from LondonJazzCollector. It is therefore a useful research map and cross-check, but not independent corroboration when it repeats those underlying sources. No explicit open-content/reuse license was found; do not bulk import or republish until the publisher confirms permission.

- Open-data docs: https://vinylstandard.com/open-data.html
- Fact-checking/methodology: https://vinylstandard.com/how-we-review.html
- Venue index: https://vinylstandard.com/venues.html

### Jazz Discography Project (jazzdisco.org)

Do not confuse jazzdisco.org with jazzdiscography.com (the BRIAN software site). Jazzdisco.org is a separate artist/label session-discography project. Its homepage displays GFDL 1.3-or-later permission language and also an 'All rights reserved' footer. The notice's scope across all individual pages, contributor material, and automated retrieval needs clarification. It is a high-value source for targeted session facts and for tracing its own source notes, but we are not treating it as an unrestricted bulk dump.

- Project home and license notice: https://www.jazzdisco.org/
- Example Blue Note discography: https://www.jazzdisco.org/blue-note-records/discography-1955/

### Additional source families

- WorldRadioHistory: digitized contemporary trade press such as Cash Box, Billboard, and Record Mirror; useful for release announcements, label/catalogue data, and contemporary chronology.
- Library of Congress and Smithsonian: institutional catalogues, archival material, oral histories, and provenance.
- Rutgers Institute of Jazz Studies: specialist discographies, periodicals, liner notes, and authorized TJD access.
- LondonJazzCollector: pressing details, label addresses, and deadwax; useful for edition/pressing metadata, not a substitute for session sheets.
- ASCAP, BMI, and GEMA: composition/rights clues; not evidence of session personnel.

### Permission questions before bulk integration

- Lord Music Reference: Is a machine-readable export, selected-leader extract, research API, or bounded research license available? May the Atlas retain normalized facts with attribution and source locators without redistributing the original database? Are CD-ROM versions 19/20 still available, and what are their export restrictions?
- Jazz Discography Project: Does the GFDL notice apply to all artist/label discography pages? Is rate-limited automated retrieval and reuse of normalized facts permitted under GFDL attribution/share-alike requirements?
- Vinyl Standard: What license governs its open JSON and underlying review-page facts? May the Atlas publish source-attributed normalized assertions, and are attribution/update/noncommercial conditions required?

Until those answers are clear, automated BRIAN page ingestion remains the only active specialist-discography integration; TJD, Jazzdisco.org, and Vinyl Standard are targeted research sources with explicit access/reuse gates.
### Official TJD contact and targeted-print option

The official CD-ROM feature page says a search can print up to 50 recording sessions at a time, including indexes. The online help also documents stable alphanumeric session numbers that are identical between TJD Online and CD-ROM versions. These identifiers could be excellent reconciliation keys if a licensed extract is ever made available, but printing 50 sessions per search is a targeted research facility, not a bulk export.

- Official contact form and publisher details: https://www.lordisco.com/contact/
- CD-ROM feature description: https://www.lordisco.com/product/the-jazz-discography-cd-rom/
- TJD session-number documentation: https://lordisco.com/tjd/help/introduction.html

The official product page still says CD-ROM Versions 19.0 and 20.0 may be available while supplies last, while the About page says all CD-ROMs are sold out. The publisher's contact page provides a form, phone, and postal address but no public bulk-data or licensing email address. A focused inquiry should ask whether any older disc remains available, whether it contains a machine-readable export, whether a project-specific export/research licence is possible, and what attribution/retention/redistribution terms apply. https://www.lordisco.com/about-tjd/
## Dig That Lick / The Jazz Encyclopedia dataset

This is a particularly promising *research corpus* for early jazz, but it is not currently an authorized bulk-ingestion source.

The 2022 Jazz Ontology paper describes the underlying commercial *Encyclopedia of Jazz: The World's Greatest Jazz Collection* as a 500-CD collection covering jazz from 1917 to 1958. Its accompanying cleaned CSV contains 9,065 tracks, approximately 2,718 sessions, 6,255 distinct tunes, 898 bands, and detailed musician/instrument strings. The researchers say they cleaned fields and reconstructed truncated personnel/instrument strings with printed booklets. This could materially improve older-jazz session coverage, but the source strings also contain approximate dates, uncertain personnel/instrument alternatives, medleys, and other scope complications.

- Research code and source description: https://github.com/ppquadrat/DigThatLick
- Cleaned dataset location cited by the paper: https://osf.io/6jes7/
- Jazz Ontology paper (CC BY 4.0 article): https://qmro.qmul.ac.uk/xmlui/bitstream/123456789/79687/2/Dixon%20The%20Jazz%20Ontology%202022%20Accepted.pdf
- OSF terms and licensing rules: https://osf.io/terms-of-use/

**Important rights distinction:** the paper is published under CC BY 4.0 and the Jazz Ontology is CC BY, but neither statement automatically licenses the underlying Jazz Encyclopedia CSV. OSF's terms say public content is reusable under the license applied by its administrator; if no license is applied, it should be treated as copyrighted by default. The GitHub repository itself does not specify a reuse license for the cleaned CSV. Therefore the Atlas importer is disabled by default and is not part of scheduled refreshes. It requires an explicit reuse-permission confirmation and a recorded permission reference before any local or network import.

If permission is obtained, the importer retains original row/session locators, date precision and uncertainty, raw personnel/composer text, and candidate-only session/recording links. It must not auto-merge performances or promote uncertain personnel and date strings. The Jazz Ontology's CC BY license applies to the ontology/model, not to the source data.

If reuse rights are later confirmed, the importer requires both `--reuse-permission-confirmed` and `--permission-reference <license-or-written-permission-url>`. A local authorized CSV can be supplied with `--input`; downloading the pinned repository copy additionally requires `--allow-network`. The permission reference is stored in the source registry. The scheduled refresh does not pass these flags and therefore cannot import this dataset.

### Institutional access lead: Rutgers University–Newark

Rutgers University Libraries currently lists **The Jazz Discography** in its database catalogue and describes it as covering more than 200,000 jazz recording sessions from 1896 to the present. The database link routes through Rutgers' library proxy rather than a public direct URL, so I have not assumed that a non-affiliate can log in remotely or use it on-site without arranging access.

The Institute of Jazz Studies is located on the fourth floor of the John Cotton Dana Library:

- 185 University Avenue, Newark, NJ 07102
- Reference: 973-353-5901
- Circulation: 973-353-5161
- Institute contact: ask_ijs@libraries.rutgers.edu
- [Rutgers database listing](https://www.libraries.rutgers.edu/databases)
- [Institute of Jazz Studies contact page](https://www.libraries.rutgers.edu/newark/visit-study/institute-jazz-studies/about-ijs/contact-ijs)

This is a strong route for targeted TJD research and potentially for discovering related archival holdings. Before visiting, confirm whether non-Rutgers researchers can use TJD at an on-campus workstation, whether appointments are required, and what printing/export options the subscription permits. Do not assume that institutional access includes a bulk export.

#### Confirmed on-site database access and additional Rutgers research tools

Rutgers' Institute of Jazz Studies research guide states that subscription databases are available to non-Rutgers visitors on public computer terminals on campus; it specifically welcomes IJS visitors to use the computer lab on the first floor of Dana Library. The same guide lists **The Jazz Discography Online** among the resources limited to Rutgers users with a NetID or on-campus public terminal. This is the clearest legitimate route found so far for a non-affiliate to consult TJD without purchasing an individual subscription.

The IJS reading room and archival collections require an appointment at least one week in advance. The current visit guide lists research appointments Monday, Tuesday, and Thursday, 10 a.m.–4 p.m. Contact `ask_ijs@libraries.rutgers.edu` before traveling; ask specifically whether TJD can be used at the public computer lab and whether session records may be printed or saved under the database's terms.

Rutgers also lists several high-value research databases:

- **RIPM Jazz Periodicals**: 105 full-text- and image-searchable jazz journals from 1914–2006, developed with periodicals contributed by IJS. This is a particularly strong lead for contemporary reviews, recording announcements, interviews, personnel notes, and citations to original discographies.
- **Entertainment Industry Magazine Archive**: digitized trade and popular publications from the 19th through 21st centuries; potentially useful for label announcements, release dates, catalogue information, and contemporary industry reporting.
- **Music Index and RILM**: bibliographic discovery tools for music scholarship, reviews, books, proceedings, and discographies. These are indexes and discovery aids rather than structured recording databases.
- **Oxford Music Online / Grove**: biographical and historical context, useful as secondary references but not substitutes for session documentation.

Access and collection-use details:
- [IJS research guide: databases](https://libguides.rutgers.edu/c.php?g=1272424&p=9334740)
- [IJS: visit and use the collections](https://www.libraries.rutgers.edu/newark/visit-study/institute-jazz-studies/visit-and-use-collections)
- [IJS contact and location](https://www.libraries.rutgers.edu/newark/visit-study/institute-jazz-studies/about-ijs/contact-ijs)

This creates a practical research path: use TJD to identify session records, then use RIPM and the IJS periodical/archive holdings to locate contemporary corroboration or original references. It still does not provide a bulk TJD export.

### Newly verified public TJD index and current scale

The current TJD Online site reports more than 500,000 jazz recordings and daily updates. Its public musician index (December 2026 snapshot) lists 254,997 individual musicians, 1,588,985 musician entries, and 276,363 recording sessions. The public index exposes musician name, instruments, session count, and recording-year range, with search and pagination. It is useful for targeted identity/instrument cross-checks, but it is not a session-level dump: the individual session contents remain part of the subscription database.

The CD-ROM Version 21 product page describes an older snapshot with 430,000 releases, 247,298 sessions, 1,423,691 musician entries, and 1,620,501 tune entries. Its help/review material says users can copy and paste session details and print up to 50 sessions at a time. That may support small, licensed research extracts if a CD-ROM copy is obtained, but it is not a documented full database export. The product page says Versions 19.0 and 20.0 may be available while supplies last, while the About page says CD-ROMs are sold out; availability must be confirmed with Lord Music Reference.

- [TJD current overview and scope](https://www.lordisco.com/about-tjd/)
- [Public TJD musician index](https://www.lordisco.com/musicians/)
- [TJD CD-ROM product details](https://www.lordisco.com/product/the-jazz-discography-cd-rom/)
- [TJD free CD-ROM demo](https://www.lordisco.com/product/the-jazz-discography-cd-rom-free-demo/)

The free demo is limited to a random sample of 100 leaders. The public musician index and free selected-discography feature are useful discovery aids, but neither is a full data dump. Avoid bulk harvesting the public index; use targeted lookups under the site's terms or request a licensed export.
