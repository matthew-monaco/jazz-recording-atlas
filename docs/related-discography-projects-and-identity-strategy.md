# Related jazz discography projects and identity strategy

Research snapshot: 2026-12-20

This project should learn from existing discography systems rather than inventing a competing data model from scratch. The strongest pattern across established projects is to organize the catalog around recording sessions and performances, connect those performances to tunes/works, and preserve the release/issue appearances that document where a performance was published.

## Existing projects to learn from

### Tom Lord — The Jazz Discography (TJD)

TJD is the closest functional precedent: a session-first jazz discography with leader/group, published album, musicians and instruments, recording date/location, tune, matrix number, and record-company release numbers. Its official help pages describe indexes and searches by leader, sideman, tune, label, and release. December 2026 public site statistics report 276,363 sessions, 1,868,497 tune entries, and 457,420 releases.

Adopt: session-first collection, musician/instrument indexing, matrix/take tracking, and many-to-many links between sessions, tunes, and release issues.

Data access: no public full export was found. Use public selected discographies and published extracts as targeted evidence; do not assume subscription access implies bulk-export rights. Revisit a licensed export if one becomes available.

References:
- https://www.lordisco.com/about-tjd/
- https://lordisco.com/tjd/help/introduction.html
- https://www.lordisco.com/tunes/
- https://www.lordisco.com/musicians/

### Jazz Discography Project (jazzdisco.org)

This separate project exposes artist discographies and label catalogs with session dates, studios, personnel/instruments, tune titles, takes/matrices, and release/catalogue identifiers. It is especially useful for Blue Note, Prestige, Riverside, Verve, and artist-specific session research.

Adopt: label-catalog ingestion and the explicit relationship between a session take, the original issue, and later reissues. Keep its assertions source-located and candidate until corroborated.

Reference: https://www.jazzdisco.org/

### BRIAN / JazzDiscography.com

BRIAN supports structured session entry and per-session JSON exchange, and public contributor discographies are distributed across artist pages.

Adopt: session-level JSON as an interchange pattern and contributor discography indexes as discovery seeds.

Important scope limitation: BRIAN session personnel may be applied to every song in a session even where some musicians sat out; release issues can be omitted. Keep personnel at session scope unless track-specific evidence exists. HTTP 403 from a runner is an access failure, not an empty discography.

References:
- https://jazzdiscography.com/
- https://jazzdiscography.com/brian-documentation-introduction/data-exchange/

### MusicBrainz and Picard

MusicBrainz provides a normalized entity graph: artists, release groups, releases, mediums/tracks, recordings, works, labels, instruments, places, and relationships. Its core data is CC0; supplementary data has separate attribution/noncommercial/share-alike terms. Its database exports include release-track links and stable MBIDs.

Picard's matching workflow and AcoustID provide proven identity-resolution patterns: audio fingerprints can link multiple encodings/pressings to a common acoustic identity, while metadata-based matches should be reviewed when evidence is weak.

Adopt: MBIDs as cross-source anchors; keep release track separate from recording; link recordings to works; use AcoustID only when audio/fingerprints are actually available; keep source relationships and confidence visible.

References:
- https://musicbrainz.org/doc/MusicBrainz_Database
- https://musicbrainz.org/doc/About/Data_License
- https://musicbrainz.org/doc/How_To_Merge_Recordings
- https://picard-docs.musicbrainz.org/en/latest/tutorials/acoustid.html

### Discogs

Discogs' monthly CC0 data dumps are useful for release variants, label/catalogue data, formats, tracklists, and Discogs master/release identifiers. The release is the pressing/edition; the master groups versions of an album. Neither is by itself proof that two differently described tracks are the same performance.

Adopt: use Discogs release IDs to identify editions and master IDs to connect related editions; use label/catalog number, country, format, barcode, and track position as release evidence. Never infer session personnel from a release artist credit.

References:
- https://data.discogs.com/
- https://support.discogs.com/hc/en-us/articles/360009334333-Terms-of-Service

### Dig That Lick / Jazz Ontology / DTL1000

Dig That Lick combines a jazz ontology, linked-data entity matching, and a curated DTL1000 corpus of 1,060 audio tracks with 1,750 improvisations. The dataset includes collected editorial metadata, manually annotated structure/style, and machine-generated solo information. Its project code includes a Jazz Encyclopedia transformation and a Lord-database-to-RDF transformation, demonstrating how multiple source discographies can be reconciled into a common graph.

Adopt: explicit ontology/relationship mapping; keep tune, session, recording, performer, instrument, and solo-performance entities distinct; record source-to-entity mappings instead of flattening all facts into track rows. DTL1000 is a useful validation/enrichment corpus, not a path to 100,000 tracks.

Next access check: inspect the public UK Data Service/OSF related resources and their data terms before importing files. Preserve the original dataset identifiers and creator attribution.

References:
- https://github.com/ppquadrat/DigThatLick
- https://github.com/ppquadrat/JazzOntology
- https://reshare.ukdataservice.ac.uk/854781/
- https://osf.io/6jm8x/

### Vinyl Standard

Its public JSON is a compact, high-yield reviewed-album source with tracklists and session-level fields. It is curated, not comprehensive. The Atlas importer now stores release appearances and session evidence without inventing unique recording entities or copying session-wide personnel onto every track.

References:
- https://vinylstandard.com/open-data.html
- https://vinylstandard.com/data/albums.json
- https://vinylstandard.com/how-we-review.html

## Canonical entity model and count definitions

Do not use one ambiguous "track count" as the quality or scale metric. Report these separately:

1. Release-track appearances: one position on one release/edition. Reissues and compilations legitimately create additional appearances.
2. Recording performances: a distinct recorded performance/take. Alternate takes, live vs studio, broadcasts, rehearsals, and materially different performances remain separate.
3. Sessions: recording events, potentially with multiple tunes/takes.
4. Works/tunes: the composition being performed; many recordings can realize the same work.
5. Spotify catalog matches: external playback references, not a count of jazz recordings or proof of identity.

A release-track row can exist before its recording identity is resolved. It should not inflate the unique recording-performance count.

## Deduplication policy

Use a staged, explainable process, not title-only fuzzy matching or connected-component merging.

### Candidate generation

Block on normalized title and likely artist/leader, then widen using:
- MusicBrainz recording MBID and other stable source identifiers;
- valid ISRC observations;
- title/artist plus duration similarity;
- release track position, release group/master, label/catalogue number;
- session date, studio/venue, leader, personnel/instruments;
- matrix number and take designation;
- AcoustID/fingerprint when audio is available.

Normalization should handle punctuation, accents, transliteration, common abbreviations, and artist-credit ordering, but preserve the original source strings.

### Identity decisions

- Same title is not enough; common jazz standards have many performances.
- Same work is not the same recording.
- Same album or Discogs master is not proof every track is identical across editions.
- Same ISRC is strong evidence but must be checked for conflicting title, artist, duration, take, and session details.
- Duration tolerance is a candidate signal (MusicBrainz guidance allows small differences across releases), not a stand-alone identity key.
- Explicit take/matrix conflicts, different session dates, live/studio status, or alternate-performance labels block automatic merge.
- A connected component is not an equivalence class: A~B and B~C does not prove A=C.
- Automatic merge is reserved for corroborated high-confidence pairs; all other pairs remain in a review queue with positive and contradictory evidence shown.
- Preserve merge decisions and reversibility.

Suggested confidence tiers:
- Exact source identity: same authoritative recording MBID or equivalent stable identifier, after contradiction checks.
- High confidence: matching title/work context, credited performer(s), duration, and session/take evidence; no contradictions.
- Review candidate: fuzzy title/artist/duration match or a shared identifier without corroboration.
- Distinct: evidence of different take, performance, session, or arrangement.

## Spotify matching policy

Spotify is a playback-link target and an additional identifier source, not the authority for historical session personnel or recording identity.

1. Try exact ISRC search first when a valid ISRC exists.
2. If absent/no result, search exact track title + artist, optionally album/year when a release appearance is known.
3. Score candidate results using title, artist-credit overlap, duration, and release/album context. Require a clear margin over the runner-up.
4. Store the Spotify track ID/URI/URL and the Atlas match decision/provenance; avoid treating Spotify artist display names as session personnel.
5. Keep matched, needs_review, not_found, and pending distinct. A quota/rate-limit/API outage must never become not_found.
6. Match at the release-track level where different remasters/edits have different Spotify objects; only propagate a Spotify link to a canonical recording when the specific performance identity is established.
7. Use Spotify API only within its current developer terms, quota, and caching requirements. Spotify currently documents isrc as a track-search filter and explicitly prohibits using Spotify Platform/Content to train AI models.

References:
- https://developer.spotify.com/documentation/web-api/reference/search
- https://developer.spotify.com/documentation/web-api/concepts/rate-limits

## Immediate implementation priorities

1. Verify the current Vinyl Standard and Wikipedia jobs actually produce artifacts and inspect row counts, not just workflow success.
2. Expand MusicBrainz acquisition beyond the small starter roster using release/artist/genre discovery and resumable paging; preserve its rate limits.
3. Make the Discogs S3 Range smoke test pass before any full dump import; then stream-parse the jazz-relevant releases rather than loading the full XML into memory.
4. Add DTL1000/Jazz Ontology import after confirming accessible files and dataset terms; use it as a crosswalk and validation corpus.
5. Expand Wikipedia discovery from ten seed albums to category/search-based jazz-album page discovery, with page IDs/revision IDs and bounded batches.
6. Prioritize public Jazzdisco artist/label indexes for targeted session gaps. Use BRIAN JSON only where access works and its scope limitations are represented.
7. Improve deduplication before increasing import volume; every new source should feed the candidate graph, not bypass the canonical identity resolver.
8. Run Spotify matching after each catalog expansion, prioritizing exact ISRCs and release-track context; expose coverage and unresolved reasons in the audit report.

## Operational reporting

Every refresh should report:
- source rows fetched, parsed, skipped, and rejected, with distinct API/access/rate-limit errors;
- new releases, release-track appearances, sessions, session tracks, and unique recording performances;
- duplicate candidates by tier and actual merges performed;
- metadata coverage by field and source, with confidence and evidence scope;
- Spotify matched / review / not-found / pending / unavailable counts;
- delta against the previous refresh.

A successful workflow is not evidence of a successful import unless its output artifact/database delta has been inspected.
