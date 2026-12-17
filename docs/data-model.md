# Data model

The relational schema is in ../data/schema.sql. It is normalized so that new metadata can be added without artist-specific columns.

| Entity | Meaning |
|---|---|
| Person and alias | Musician, writer, contributor, canonical and alternate names |
| Musical group | Named ensemble or session group |
| Instrument | Controlled instrument vocabulary |
| Musical work | Composition independent of any performance |
| Work credit | Composer, lyricist, arranger, librettist, translator |
| Recording | One unique captured performance |
| Recording credit | Leader, sideman, and other recording-level personnel |
| Credit instrument | One or more instruments for a performer on a recording |
| Release and release track | Every album/single/reissue appearance |
| Source assertion | Source-backed claim about an entity field |
| External identifier | MusicBrainz, Discogs, Wikidata, and other IDs |
| Merge decision | Auditable and reversible identity resolution |
| Spotify match | Optional track match and confidence metadata |

## People and credits

A person has canonical name and optional birth/death dates with precision. The display layer can render Name (YYYY–YYYY), instrument while retaining structured dates. Credits are recording-specific, so personnel can differ between tracks on one album. One credit can carry multiple instruments.

## Works and writers

Composer and lyricist credits belong to the musical work, not automatically to every recording. Recording-specific arrangements can be represented separately.

## Dates

Dates use ISO-like strings plus precision (year, month, day, unknown). Confidence and source assertions preserve why a date is believed. Recording date and earliest known release date are independent. Release appearances remain queryable so earliest date can be recalculated as evidence improves.

## Extending the schema

Add rows, controlled vocabularies, and migrations rather than artist-specific columns. New source types, identifiers, roles, instruments, genres, and review states should be documented. Never delete raw source evidence when canonical entities are merged.
