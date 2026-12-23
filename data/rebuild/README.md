# Clean rebuild workspace

This is the new, isolated research and publication workspace. It does not import the legacy catalog.

- queue.json: curated album research queue; one album per transaction.
- dispatch.json: one-shot request consumed by the Actions workflow when changed on main. Set album_id and publish_to_site; research-only is the safe default.
- people.json: reusable person identity/date cache.
- research/: per-album source evidence and missing-field reports.
- published/: clean catalog records admitted through the publication gate.
- state.json: queue cursor and run outcomes.

The workflow can be started manually from Actions, or by updating dispatch.json on main. A research-only request gathers and validates metadata without changing the live site catalogue. Publication remains gated by the strict album validator and an explicit publish_to_site: true request.
