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
- Prefix `note` with `*` only when a track/version first appeared as part of a later edition or reissue of that same album (for example, a bonus track or alternate version explicitly issued on a later reissue of that album). Do not include or mark material merely because it later appeared on a separate album, compilation, or unrelated release—even if it comes from the same recording session.\n- For every `*` track, set `later_release_label` to a short visible label naming the specific later edition/reissue and year. The review page displays this as a small pill beside the track title. The asterisk and label must refer to the same later-first-appearance event.

The page reads `tracks.json` in the browser and groups the view by album. It is not imported into the existing application and does not alter the live catalogue, build pipeline, or existing database.


## Automated no-AI import

A queue-based Python importer now lives in [`data/wikipedia-importer/README.md`](../../data/wikipedia-importer/README.md). It reads Wikipedia article structure directly, has no AI/API dependency, and is tested on a feature branch before queue submissions are committed to this experimental dataset.
