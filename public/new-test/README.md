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
- Prefix `note` with `*` only when the track first appeared after the original album program (for example, as a bonus track on a later reissue). Do not mark tracks that were already on the original release, even if they later appeared on compilations or other editions.\n- For every `*` track, set `later_release_label` to a short visible label naming the first release/edition and year, such as `Appears on 1992 rerelease` or `Appears on 2008 reissue`. The review page displays this as a small pill beside the track title. The asterisk and label must refer to the same later-first-appearance event.

The page reads `tracks.json` in the browser and groups the view by album. It is not imported into the existing application and does not alter the live catalogue, build pipeline, or existing database.
