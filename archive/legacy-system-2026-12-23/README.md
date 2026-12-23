# Legacy system snapshot — 2026-12-23

This directory preserves the repository's pre-reset metadata and implementation as it existed at commit b246f0888402af6ad0839e2027af1567b60f573d.

It is an archival snapshot only. It is not imported into the replacement catalog and must not be treated as clean source data.

Included:
- data/: SQLite schema, manifests, album batches, queues, cached matches, failure records, and catalog inputs
- src/: published catalog JSON and frontend data/type contracts
- scripts/: legacy ingestion, matching, validation, export, and audit scripts
- .github/workflows/: legacy automation definitions
- docs/: legacy architecture, source policy, and operational documentation

Original commit: https://github.com/matthew-monaco/jazz-recording-atlas/commit/b246f0888402af6ad0839e2027af1567b60f573d
Original tree: b246f0888402af6ad0839e2027af1567b60f573d

The older pre-pilot catalog archive remains separately preserved at archive/catalog-pre-pilot/.
