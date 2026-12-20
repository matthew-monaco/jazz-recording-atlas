# Wikipedia citation source audit

Snapshot: 2026-12-20. Initial curated seed set; this is a discovery sample, not a representative sample of all jazz Wikipedia pages.

## Initial crawl

Ten album pages produced 409 reference entries, 361 external links, and 122 distinct domains.

| Album page | References | External links |
|---|---:|---:|
| Kind of Blue | 126 | 136 |
| A Love Supreme | 68 | 51 |
| The Shape of Jazz to Come | 39 | 16 |
| Time Out | 34 | 25 |
| Giant Steps | 32 | 28 |
| Mingus Ah Um | 29 | 25 |
| Blue Train | 25 | 37 |
| Saxophone Colossus | 24 | 17 |
| Somethin' Else | 17 | 13 |
| Moanin' | 15 | 13 |

The automated source inventory distinguishes citations with no external URL from unclassified domains and separates Wayback mirrors from original publishers. The first pass found:

- 214 citation entries without an external URL;
- 64 citations with domains not yet assigned to a known source family;
- 64 citations containing a Wayback mirror;
- 23 major-press citations;
- 19 chart/trade or certification citations;
- 16 specialist-press citations;
- 15 Internet Archive citations and 15 Google Books citations;
- 13 periodical-archive citations;
- 7 institutional-archive citations;
- 6 AllMusic citations, 2 Discogs citations, and 2 JazzDisco citations.

These are citation-level family counts, not quality ratings. A citation may contain multiple URLs, and the same source may appear in several album pages.

## Most frequent external-link domains

| Domain | Links | Likely use |
|---|---:|---|
| web.archive.org | 66 | Archived copies of older source pages; resolve the original publisher where possible |
| billboard.com | 19 | Contemporary chart/trade coverage and release context |
| archive.org | 16 | Digitized books, documents, and recordings; check item-level rights and access |
| books.google.com | 15 | Bibliographic discovery and limited book previews |
| allmusic.com | 15 | Album/release credits and discography cross-checks |
| rollingstone.com | 12 | Reviews and historical context |
| worldradiohistory.com | 12 | Scanned Billboard, Cash Box, Record Mirror, and other periodicals |
| officialcharts.com | 10 | Chart and release chronology |
| musicbrainz.org | 10 | Existing catalog records; useful cross-reference, not independent confirmation |
| npr.org | 7 | Reviews, interviews, and historical context |
| allaboutjazz.com | 6 | Specialist reviews and interviews |
| loc.gov | 6 | Institutional catalog and National Recording Registry records |
| discogs.com | 6 | Release/edition cross-checks |
| worldcat.org | 6 | Library catalog records and discovery of printed discographies |
| riaa.com | 5 | Certification and release context |
| ultratop.be | 5 | Chart history |
| jazzwise.com | 4 | Specialist articles and interviews |
| bpi.co.uk | 4 | Certification and release context |
| tomhull.com | 4 | Independent jazz criticism and discography notes |

## Source families worth prioritizing

### Session and personnel research

The initial ten album pages do not yet point directly to Tom Lord's *The Jazz Discography* or the BRIAN discography site. They do surface books, label newsletters, institutional archives, and specialist articles. For session-level facts, the strongest next leads remain TJD, specialist discographies, original liner notes, session sheets, and institutional archives. The next crawl should include musician discography pages, session-specific articles, and less-famous albums selected from recording-level gaps.

### Periodicals and trade publications

WorldRadioHistory's scanned Billboard, Cash Box, and Record Mirror issues are valuable for contemporary release dates, catalogue announcements, advertisements, chart history, and reviews. These sources should not be treated as evidence of who played on a session unless the article explicitly reports that fact.

### Institutional archives and books

Library of Congress National Recording Registry materials, Smithsonian history pages, WorldCat records, Google Books, and Internet Archive book records can lead to authoritative histories, liner-note research, and printed discographies. Rutgers' Institute of Jazz Studies also provides on-site access to **RIPM Jazz Periodicals**, a full-text and image-searchable collection of 105 jazz journals from 1914–2006; this is a particularly promising source for contemporaneous reviews, interviews, recording announcements, and personnel notes. Use page-level locators and library access conditions. An Internet Archive or Wayback copy is an access path, not necessarily the original source or a reuse license.

### Specialist press and label sources

All About Jazz, Jazzwise, Jazz.com, Tom Hull's reviews, and archived Columbia Jazz newsletters can provide useful secondary context and references to original materials. Blue Note and other label pages can be strong sources for edition-specific release facts. Review and interview content should not be generalized into track-specific personnel credits without explicit scope.

### Charts and certification

Billboard, Official Charts, RIAA, BPI, Ultratop, and national chart sites are appropriate for chart positions, certification, and release chronology. They are not substitutes for session discographies or liner notes.

## What the initial sample did not establish

- No citation to Tom Lord TJD appeared in these ten album pages.
- The BRIAN discography site did not appear in the initial references.
- The two JazzDisco citations show that specialist sessionography links do appear, but the sample is too small to estimate frequency.
- Many links are archived copies; these should be deduplicated against their original domains before source-priority decisions.
- The 10 seed pages are high-profile albums and are biased toward reviews, chart history, and album retrospectives.

## Next crawl strategy

1. Expand from popular albums to artist discography pages and album pages selected from the field-level gap audit.
2. Target recordings missing session date, studio/venue, or performer/instrument evidence; group targets by artist and known release.
3. Track recurring cited sources by domain and source family, then prioritize sources that support the actual missing field.
4. For each promising citation, follow through to the original source and capture exact edition, page, section, track, or session locator.
5. Keep access status distinct from absence: a blocked, archived, paywalled, or unavailable source is not a negative metadata result.

The workflow `Discover Wikipedia album sources` now uploads both the raw citation leads and an aggregated `wikipedia-source-inventory.json` artifact. The summary is discovery assistance only; it does not import or promote metadata.

## Additional targeted pages: direct session-discography citations

A targeted web search beyond the first ten album pages found several stronger leads. These pages are now in the multilingual citation-discovery seed list:

- **The Jazz Discography** (English Wikipedia): documents TJD's sessionography scope and cites the official TJD service, historical discography reviews, and its source base (earlier discographies, jazz periodicals, record-company catalogues, Cadence, collectors, musicologists, and historians).
- **Don Lamond** (English Wikipedia): explicitly attributes a count of 549 recording sessions (1943–1982) to Tom Lord's *The Jazz Discography*. This is a direct TJD reference, although the article does not expose the underlying session records.
- **Down Through the Years: Live at Condon's New York** (Italian Wikipedia): cites a JazzDiscography.com leader entry for recording date and location, musicians, track titles, durations, authors, and arrangers. It also identifies CD back-cover notes as the source for track-level details. This is unusually close to the Atlas's recording/session metadata scope.
- **Zoot at Ronnie Scott's** (Italian Wikipedia): cites JazzDisco.org's Zoot Sims discography and Ronnie Scott catalogue, alongside AllMusic, Discogs, and a label discography.
- **Tom Lord** (German Wikipedia): gives historical details about the print and CD-ROM editions and cites the official TJD product page.

These findings change the source-priority picture: JazzDiscography.com and JazzDisco.org should be treated as high-priority specialist sessionography leads, not merely generic websites. Their records still need field-level review and source provenance; do not automatically accept a whole session's personnel as track-specific where the source does not distinguish which musicians played on each tune.

The citation workflow now accepts full article URLs from different Wikipedia language editions. The structured album metadata collector remains English-language and uses the separate curated album seed file; the multilingual source-page seed file is for citation discovery only.
