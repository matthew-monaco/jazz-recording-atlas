# Clean rebuild workspace

This is the new, isolated research and publication workspace. It does not import the legacy catalog.

- `queue.json`: album research order; one album per transaction.
- `people.json`: reusable person identity/date cache.
- `research/`: per-album source evidence and missing-field reports.
- `published/`: clean catalog records admitted through the publication gate.
- `state.json`: queue cursor and run outcomes.

The pilot workflow is manual-only and does not publish to the live site unless explicitly dispatched with the publication input enabled.
