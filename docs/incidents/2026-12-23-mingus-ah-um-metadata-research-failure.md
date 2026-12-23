# Incident: Mingus Ah Um metadata research timeout

Date: 2026-12-23  
Workflow run: [#85 / 51463111778](https://github.com/matthew-monaco/jazz-recording-atlas/actions/runs/51463111778)  
Album: Mingus Ah Um — Charles Mingus

## Outcome

The research job exceeded its 18-minute step limit and failed before validation, catalogue export, or Pages deployment. The album was not published and must not be counted as complete.

The durable checkpoint was preserved. It contains all nine original-programme recording rows, the selected MusicBrainz release (f9754b8f-15ae-45bf-9cc4-603e925fee04), release-history evidence, and MusicBrainz personnel/composer relationships. The checkpoint records edition-history, secondary enrichment, and person enrichment as completed. Spotify track IDs were still unresolved.

The Actions job summary did not expose usable live logs through the available job-log endpoint. Therefore the exact final network request that stalled cannot be proven from the run. The checkpoint's last stage marker was person enrichment, while the absence of a completed Spotify checkpoint means Spotify matching had not been durably completed.

## Confirmed pipeline defects

1. **Wikipedia was conditional on missing MusicBrainz fields.** Because the first MusicBrainz pass marked its required metadata fields as present, the Wikipedia lookup was skipped entirely—even though Wikipedia has useful track-number-specific credits and session dates.
2. **The Wikipedia parser discarded track-number semantics.** It retained a loose album-personnel lead rather than applying credits such as John Handy's alto saxophone on track 1 versus tenor saxophone on track 2, and Willie Dennis's trombone only on selected tracks.
3. **Spotify fallback was not adequately bounded or observable.** Per-track search could traverse four query tiers with four retries and 25-second request timeouts. There was no durable per-track Spotify checkpoint or progress message around those requests. This could consume the research-step budget without showing which lookup was slow.
4. **Optional musician life-date enrichment was coupled to the required-metadata gate.** Life dates are useful display enrichment, but their absence should not prevent Spotify ID matching or catalogue publication when the actual required personnel name and instrument are known.

## Corrective changes in this branch

- Configure the exact Wikipedia article URL for Mingus Ah Um.
- Always cross-check Wikipedia after the primary MusicBrainz/Discogs pass, even when MusicBrainz fields appear complete.
- Parse Wikipedia's track-indexed personnel section into per-recording credits; preserve track-specific instrument changes and source locators.
- Parse explicit track-number/session-date notes into ISO recording dates.
- Store album-level Wikipedia facts and source URL in the research report.
- Save each recording before optional musician enrichment, remove the duplicate person lookup from the recording-fetch loop, and checkpoint person enrichment as it proceeds.
- Treat musician life dates as optional enrichment rather than a hard publication prerequisite.
- Bound Spotify API retries/timeouts and per-track fallback tiers; add per-release/per-track progress telemetry and durable Spotify-stage checkpoints.

## Acceptance criteria

- Unit tests cover indexed personnel, differing instruments by track, track-number-specific recording dates, and Wikipedia cross-checks when MusicBrainz data is already complete.
- Full rebuild/export tests pass.
- A Mingus retry demonstrates Wikipedia credits/dates in the report, all nine original tracks retained, and Spotify IDs either matched with evidence or explicitly left unresolved.
- Validation and deployment remain separate gates. Mingus only becomes complete after the live Pages deployment succeeds.
