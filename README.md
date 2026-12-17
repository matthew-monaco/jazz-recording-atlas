# Jazz Recording Atlas

A public, metadata-first discovery archive for jazz recordings.

The Atlas is organized around **unique recordings**, not album listings. It aims to connect tracks to the musicians who performed on them, their instruments, the works and writers behind them, recording dates, and the earliest known release of each recording. Reissues and compilations are treated as release appearances of an existing recording wherever the evidence supports that match.

## Project goals

- Cover jazz and closely related styles, from foundational historical sessions to a broad range of later artists.
- Credit the album artist and track-level sidemen, with instruments and biographical dates where reliable.
- Distinguish a work (the composition), a recording (a particular performance), and a release (an issue containing that recording).
- Preserve source evidence, uncertainty, date precision, and competing claims rather than silently presenting guesses as facts.
- Find Spotify playback matches in batches where possible; show an explicit “not found on Spotify” state when no reliable match exists.
- Offer search and sorting by shuffle, title, recording date, and earliest release date.

## Status

Early foundation stage. The schema, ingestion pipeline, source policies, and interface are being established before large-scale data import. Sample interface content, when present, is illustrative and is not verified archive data.

## Planned architecture

- **Data ingestion and curation:** Python tooling for bulk imports, normalization, candidate matching, and review.
- **Canonical metadata store:** relational schema with source assertions and reversible merge decisions.
- **Public site:** React, TypeScript, and Vite, consuming generated static JSON.
- **Hosting:** GitHub Pages.
- **Playback:** Spotify's supported embed/player interfaces, subject to their current platform terms and capabilities.

See [Architecture](docs/architecture.md), [Data model](docs/data-model.md), and [Sources and licensing](docs/sources-and-licensing.md).

## Data and licensing

The repository's MIT license applies to the project's code unless a file says otherwise. It does **not** automatically relicense imported metadata, images, audio, or third-party databases. Each source must be used under its own terms, with provenance and required attribution retained. See [Sources and licensing](docs/sources-and-licensing.md).

## Contributing

The most useful contributions are well-sourced corrections to personnel, instruments, session dates, composition credits, and earliest-release evidence. Please include the source and explain whether a claim is directly documented, inferred, or uncertain. Avoid adding unsourced credits or treating a reissue date as the first release date.
