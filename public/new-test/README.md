# Wikipedia track metadata experiment

This directory is an isolated, review-only experiment on the `experiment/wikipedia-track-metadata` branch.

- `index.html` is a standalone static review page.
- `tracks.json` is the append-only experimental dataset.
- Each object in `tracks` represents exactly one track.
- Album artist, album title, earliest release year, and record label repeat on every track so tracks remain independently sortable.
- Personnel is track-scoped. Do not infer individual track credits from an album-wide roster; preserve scope/uncertainty in `personnel_scope` and `personnel_status`.
- Keep the source Wikipedia URL on every track in `source_url`; add all corroborating or conflicting references in `source_urls` so the review page displays every relevant source.
- When a credit or fact needs human review, append `(Disputed)` directly to the affected name/value, explain the conflict in `extra_notes`, and include all relevant confirming/conflicting URLs in `source_urls`. This makes cases searchable with browser Find (`Ctrl+F`) for `Disputed`.
- Mark uncredited musicians by appending `(Uncredited)` to their instrument/personnel tag, and place all uncredited musicians at the bottom of the personnel list.
- For required missing values, use an explicit `CATEGORY NOT FOUND` string. Lyricist may be `NOT APPLICABLE` when the track has no lyricist.
- Prefix `note` with `*` when the track first appeared on a later reissue/re-release/remaster rather than the original album program.

The page reads `tracks.json` in the browser and groups the view by album. It is not imported into the existing application and does not alter the live catalogue, build pipeline, or existing database.
