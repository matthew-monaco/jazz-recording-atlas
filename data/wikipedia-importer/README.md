# No-AI Wikipedia album importer

This importer is a deterministic Python program. It does **not** call an AI model or require an API key. GitHub Actions runs it using the repository's existing \`requests\` and \`mwparserfromhell\` dependencies.

## Submit a queue

There are two ways to submit URLs:

1. Add one Wikipedia album URL per line to \`data/wikipedia-importer/queue.txt\` and push the change to \`main\`.
2. Open **Actions → Import Wikipedia albums (no AI) → Run workflow**, paste multiple URLs into the \`urls\` field, and run it. Leave \`dry_run\` off to import successful albums.

The workflow processes URLs sequentially. It skips albums already represented in \`public/new-test/tracks.json\`, continues after individual failures, appends all successful tracks in one update, and leaves failed URLs in the pending queue for a later retry. Each run stores a JSON report in \`data/wikipedia-importer/reports/\` and uploads a downloadable report artifact.

A push to the feature branch runs a preview only. A push to \`main\` or a normal manual run imports successful albums automatically. The experimental page is deployed after a successful import.

## What it extracts

- Album title, artist, release year, label, and recording date(s) from the album infobox.
- Track titles, exact durations, and the Wikipedia \`Writer(s)\` column from track-listing tables.
- Album personnel lists, including explicit side/track assignments when present.
- Side-specific recording dates when the infobox lists multiple dates in the same order as the track-listing sides.

When Wikipedia gives one undifferentiated personnel roster, the importer repeats that roster per track and explicitly labels it album-level rather than claiming track-specific credits. When side/track assignments are provided, it applies those assignments to the matching tracks and retains unscoped musicians across the album.

## Conservative behavior and known limits

This is a parser, not an AI. Wikipedia pages are not standardized, so a page with an unfamiliar layout may be reported as failed instead of being partially imported. The importer currently supports standard \`Infobox album\` templates, \`Track listing\` sections containing wikitable track tables, and bullet-list \`Personnel\` sections.

The album article's \`Writer(s)\` column does not always separate composers from lyricists. The initial test set has explicit, reviewable song-credit mappings for its common standards. For unrecognized tracks, the importer preserves the listed writer(s), marks the lyricist \`CATEGORY LYRICIST NOT FOUND\`, and explains that the roles need review. It does not invent lyricists or silently label an unknown track instrumental.

Only tracks in the article's actual track-listing tables are imported. Tracks mentioned only in prose as appearing on a different album or compilation are not added. Separate-album repackagings such as *Blue Haze*, *Walkin'*, and *Bags' Groove* are not treated as reissues of these 10-inch albums. The importer does not currently infer bonus-track/reissue asterisks; unfamiliar later-edition track tables should be reviewed before import.

## Test batch

\`queue.txt\` starts with five requested URLs. \`Miles Davis, Vol. 3\` is already in the catalogue and is intentionally included to test duplicate detection. The other four pages exercise:
- a personnel list with both side and track-specific assignments;
- a multi-session album with different recording dates by side;
- a simple two-track album;
- a page that mentions a second take only in prose as part of a separate later album.

No live-catalogue files are modified; this importer writes only to \`public/new-test/tracks.json\`.
