# Architecture

## Core design

The primary object is a **unique recording**: one particular performance captured at a session. Keep three concepts separate:
- **Work:** the underlying composition.
- **Recording:** a particular performance of that work.
- **Release:** an issue (album, single, reissue, compilation, archival issue) containing the recording.

An album track is a release appearance, not automatically a unique recording. Reissues and compilations point to the same recording when evidence supports it.

## Pipeline

Bulk source files and curated references → staging and normalization → candidate identity resolution → canonical relational store → review and provenance → static JSON export → React/TypeScript site.

Python handles imports, normalization, fuzzy candidate generation, Spotify matching, and export. SQLite is the initial portable curation store; the relational design can move to PostgreSQL when collaborative editing or scale warrants it. The public site is static and must never contain database credentials or Spotify client secrets.

## Evidence and uncertainty

Every imported claim is evidence, not truth by default. Keep source assertions with source, locator, confidence, and review status. A year-only claim must not be rendered as a precise day. Contradictions remain visible for review.

Store recording date separately from release date. Do not assign a recording date after a credited performer's documented death; flag the contradiction rather than silently correcting it. Derived estimates must remain candidate assertions with their method and evidence.

Earliest release is derived from release appearances linked to the same recording. Account for date precision and territory. Unknown or disputed dates cannot be treated as confirmed chronology.

## Identity resolution

Matching is multi-signal: normalized title, duration (with tolerance), work identity, personnel lineup, session/date context, label/catalog data, and source identifiers. Generate explainable candidates; never merge solely on title. A few seconds of duration variance is normal across transfers and editions. Different performances of the same composition remain distinct. Merge decisions are reversible.

## Spotify

Spotify is enrichment, never the archive's source of truth. Match candidates in controlled batches and retain query, track ID, confidence, and review status. The public site shows an explicit no-match state. Playback uses supported Spotify embed/player interfaces and never hosts or proxies audio.

## Commands

- npm run dev — local interface
- npm run typecheck — TypeScript validation
- npm run build — production build
- Python tooling is documented in scripts/README.md.

## Album and session browsing

The public interface groups `releaseAppearances` by source release ID to browse album editions and track listings. Each release-track appearance links back to its unique recording; distinct editions remain distinct, and release artist credits are not displayed as session personnel. Session browsing groups only source-backed `recording_session` records already linked to catalog recordings, preserving each session ID, source, locator, date precision, location, roster, confidence, and match status. These links remain candidate/review evidence; session-wide rosters are not copied to recording personnel. Unmatched source tracks remain in the review queue. Recording-date similarity or shared album membership alone is not enough to infer a recording session.

## Personal favorites and listening lists

The frontend supports visitor-owned favorites and named listening lists using browser `localStorage` under the versioned key `jazz-atlas-personal-library-v1`. The stored payload contains recording IDs and list names only; it is not sent to the catalog backend and requires no account. If browser storage is unavailable or malformed, the interface remains usable for the current session. Clearing browser site data removes these collections. This feature does not imply cross-device sync or server backups.
