# Specialist session-discography ingestion

## BRIAN-published reports

`scripts/ingest_brian_discographies.py` fetches only explicitly curated HTTPS report URLs on `jazzdiscography.com`. It does not crawl the 400+ leader directory. Requests are identified with a project user-agent and delayed between pages.

The importer follows only the report's own allowlisted intro link, when present, to capture compiler, editor, publication date, primary/online source lists, and bibliography. It preserves session-level date, location, label, leader, roster text, report URL, and source line locator. It stores track title, track position, source duration, composer text, and performance notes separately from canonical recording data.

### Matching and evidence policy

A report track is linked to a catalog recording only as a **candidate** when:
- its normalized title exactly matches a catalog title (including a conservative title variant);
- at least one musician in the report's session roster matches an existing performer credit on that recording; and
- an existing recording-date year does not conflict with the session year.

Ambiguous matches are queued as `needs_review`; no overlap or no exact title leaves the track unmatched. Candidate date/location assertions are written to `source_assertion` and remain unaccepted. Session-wide personnel are stored on `recording_session`, not copied to each track's performer credits. Performance-specific notes are retained separately. Durations are release/session evidence and do not overwrite recording duration.

BRIAN reports are valuable because they are session-oriented and often document a report compiler, source list, source notes, session dates, studios, personnel, tracklists, composers, and timings. However, individual entries can still be speculative, approximate, incomplete, or contradictory. The importer lowers confidence when notes flag uncertainty. Always inspect the source note and cited underlying source before accepting an assertion.

The BRIAN data-exchange JSON format is not used as a bulk source: its own documentation warns that session personnel are applied to every song during exchange and issue records are omitted.

## Initial coverage

The initial seed file contains report pages for Kenny Barron, Bill Barron, Joe Henderson, Abbey Lincoln, Duke Pearson, and all four Art Farmer periods. These URLs are curated, but currently inaccessible from GitHub-hosted runners (HTTP 403). These are selected because their report pages expose session chronology, recording locations, rosters, and track details and because their discographies cite specialist literature, labels, archives, and original documentation. Expand the seed list from actionable catalog gaps and Wikipedia citation leads; prefer targeted pages over a broad indiscriminate crawl. GitHub Actions returned HTTP 403 for every curated report URL during the first live smoke test. The importer therefore remains available for authorized/manual runs but is deliberately removed from the scheduled catalog refresh. A manual workflow records page availability separately from zero results. Do not work around the 403 with proxies or access-control evasion; seek permission or an approved export from the site maintainers first.

## Tom Lord's *The Jazz Discography*

TJD Online remains a proprietary, continuously updated subscription resource. Its October 2026 help page describes 57,923 leaders, 275,491 sessions, 1,584,460 musician entries, and 1,861,000 tune entries, including session dates, locations, musicians/instruments, tune titles, matrix numbers, and release identifiers. Its About page says CD-ROMs are sold out. No public full database dump or documented machine-readable export/API was identified. Ask Lord Music Reference about a licensed research export or project-specific access; do not scrape subscription-only pages or use unauthorized copies.

## Brian Rust's *Jazz and Ragtime Records (1897–1942)*

Mainspring Press makes a searchable PDF of the sixth edition available. Its pages are inconsistent about reuse terms: the current free-discographies landing page says personal/non-commercial use and prohibits AI extraction, while a separate 2025/2026 article states that the data are in the public domain and may be copied, revised, incorporated into other works, and AI-harvested, while reserving commercial publication rights in the complete work and the Brian Rust name. The PDF's own notice must also be checked.

Because of this conflict, this project does **not** automatically ingest or redistribute the PDF. Obtain written clarification from Mainspring Press about the operative terms for AI extraction and reuse, then implement a parser only if permission is clear. The book is also explicitly described by its publisher as outdated and containing speculative or erroneous personnel listings; any future extracted facts must remain low-confidence candidates and be checked against stronger sources.

## Source hierarchy in practice

For session date, location, venue, and personnel, prefer primary session documentation (AFM contracts, studio logs, original session sheets, label archives, original liner notes) and well-cited specialist discographies. Treat TJD and carefully sourced BRIAN reports as strong secondary evidence, but preserve each report's own uncertainty and bibliography. Treat old or poorly sourced compilations such as the Rust sixth edition as discovery leads unless corroborated. Release-edition dates must never be substituted for session dates.

## Source families identified in the first BRIAN pages

Reviewing the selected leader-page bibliographies reveals several research paths beyond MusicBrainz and Discogs:

- **Label discographies and archives:** Michel Ruppli's Blue Note and Atlantic label discographies; Blue Note/Atlantic session documentation; ABC recording ledgers; Mosaic and reissue documentation.
- **General specialist discographies:** Tom Lord, Michel Ruppli, Walter Bruyninckx, Jørgen Grunnet Jepsen, Erik Raben, and artist-specific works such as Chris Sheridan's *Brilliant Corners* and Jeff Sultanof's Thelonious Monk discography.
- **Institutional and archival sources:** Library of Congress; Rutgers Institute of Jazz Studies; Montreux Jazz Festival / Montreux Sounds; AFM Local 802 contracts.
- **Periodicals and contemporary documentation:** *Cadence*, *Coda*, *Down Beat*, *Jazz Journal International*, *The Michigan Chronicle*, and other newspaper/journal reports.
- **Rights and collecting societies:** ASCAP, BMI, and GEMA for composition/rights clues (not proof of recording personnel).
- **First-person and session-specific evidence:** artist interviews, musician datebooks, original liner notes, label release sheets, and contributor correspondence cited in individual session notes.

These bibliographies are not uniform and the source list on a leader introduction page may support the discography as a whole rather than every session. Session notes that identify a particular AFM contract, datebook, liner note, or newspaper citation are stronger, more precisely scoped leads. The next extension should preserve intro-page compiler/source bibliography metadata and follow only citations that are relevant to the missing field. Do not assume a general bibliography proves each entry.
## Additional candidate: Vinyl Standard open JSON

Vinyl Standard publishes static JSON for reviewed albums, musicians, and labels. Its schema includes album/session date and studio, label/catalogue number, tracklist, personnel and instruments, Discogs master identifiers, and musician/label indexes. Its fact-checking methodology explicitly identifies its source hierarchy:

- Session date, studio, personnel, and matrix data: Jazz Discography Project (jazzdisco.org).
- Album title, release track order, and critical context: Wikipedia.
- Label credits, catalogue numbers, producers, and engineers: Discogs original-pressing entry.
- Pressing details: LondonJazzCollector.
- Liner notes are used when physically consulted and checked against session listings.

Vinyl Standard is a curated secondary review set, not a comprehensive discography. It says its factual data are sourced primarily from Jazzdisco, Wikipedia, Discogs, and LondonJazzCollector; therefore it is useful as a field-specific discovery map and cross-check, but **not independent corroboration** of facts copied from those same sources. Its public JSON has no explicit reuse/redistribution license identified in the pages reviewed. Do not bulk import or republish it until the publisher confirms terms. Use individual pages as research leads and retain the original underlying source citation.

Reference: https://vinylstandard.com/open-data.html
Reference: https://vinylstandard.com/how-we-review.html
Reference: https://vinylstandard.com/venues.html

## Jazz Discography Project (jazzdisco.org)

Do not confuse jazzdisco.org with jazzdiscography.com. The former is the Jazz Discography Project and publishes artist/label session discographies with dates, locations, personnel/instruments, matrix numbers, issue data, and source notes. Its homepage includes an explicit GNU Free Documentation License 1.3-or-later permission notice, but also displays an 'All rights reserved' footer. The scope of the GFDL notice across all content, contributor rights, and automated retrieval/reuse should be confirmed with the maintainers before bulk ingestion. Until then, use it as a high-value source for targeted verification and citation discovery, not as an unrestricted bulk feed.

References: https://www.jazzdisco.org/ ; https://www.jazzdisco.org/blue-note-records/discography-1955/

## Other field-specific sources found in the first sample

- WorldRadioHistory scans of contemporary trade press (Cash Box, Billboard, Record Mirror): release announcements, catalogue details, label changes, and dates.
- Library of Congress and Smithsonian: institutional collections, oral histories, archival catalogues, and provenance.
- Rutgers Institute of Jazz Studies: specialist discography bibliography, periodicals, liner notes, and primary research access.
- LondonJazzCollector: pressing, label-address, and deadwax evidence; useful for release/pressing metadata, not session personnel by itself.
- ASCAP/BMI/GEMA: composition and rights clues; not evidence that a composer performed on a recording.

These sources must be ranked by the field they can actually support. A release advertisement can corroborate a release date, not a recording-session date; a rights registry can help identify a composition, not the lineup; a label pressing guide can help distinguish editions, not prove track-specific personnel.