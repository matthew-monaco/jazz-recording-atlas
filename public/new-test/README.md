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


## No-AI Wikipedia importer

A deterministic importer lives at scripts/import_wikipedia_albums.py; its queue workflow is .github/workflows/import-wikipedia-albums.yml.

1. Open **Actions → Import Wikipedia jazz albums (no AI) → Run workflow**.
2. Paste one English Wikipedia album URL per line. The five initial test pages are prefilled.
3. The runner fetches Wikipedia's rendered article through the MediaWiki API and parses the infobox, track-listing tables, and personnel section. It does not call an AI service and needs no API key.
4. URLs are processed sequentially. Existing albums are skipped, unparseable pages are reported for review, and successful albums are appended to tracks.json.
5. Successful additions are committed directly to main; the existing Pages deployment workflow then publishes the updated review page.

GitHub Actions concurrency prevents two importer queues from writing the catalogue simultaneously. The parser is deliberately conservative and does not infer reissue bonus tracks. Personnel side/track annotations are applied when parseable; otherwise the page's roster is marked album-level. Lyricist identification is currently a small explicit mapping for standards in the initial test batch; unknown titles default to NOT APPLICABLE and need review if the underlying song has lyrics. This is a no-AI parser, not a general-purpose music researcher.
