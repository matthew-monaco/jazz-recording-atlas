# Spotify matching outage: three consecutive album research failures

**Date:** 2026-12-23/24  
**Affected runs:** Mingus Ah Um (51467438875), The Sidewinder (51469227325), A Love Supreme (51470249432)

## Finding

These were not three independent Spotify catalogue misses. All three saved research reports show the same failure at the Spotify Web API album-search stage:

- Mingus Ah Um: 0/9 Spotify IDs; album search returned HTTP 429.
- The Sidewinder: 1/5 IDs had already been matched through an earlier release-embed path; album search then returned HTTP 429. The remaining four per-track searches were explicitly marked not run.
- A Love Supreme: 2/3 IDs had already been matched; album search then returned HTTP 429. The remaining per-track search was explicitly marked not run.

The exception text preserved the endpoint and status but did not preserve Spotify's response body or Retry-After header. Therefore the historical runs cannot now be classified conclusively as a short-window rate limit versus the Personal-tier account quota error (reason QUOTA_EXCEEDED). The unmatched combined Pursuance/Psalm track is a possible later catalogue-representation edge case, but the report proves its track search was not run; it was not the cause of this run's failure.

## Root cause in the client

1. `spotify_api_get` and `spotify_token` parsed Retry-After but capped the wait at five seconds. Spotify documents Retry-After as the minimum number of seconds to wait. A longer value was therefore retried too early.
2. The client treated every HTTP 429 as the same condition. Spotify's current Personal-tier documentation distinguishes a temporary rate limit from `QUOTA_EXCEEDED`; quota errors should not be retried as if a short cooldown will fix them.
3. The workflow concurrency group included `github.run_id`, making every run a different concurrency group. This did not serialize jobs sharing the same Spotify app/account.
4. When the album lookup exhausted retries, the code correctly stopped issuing per-track searches, but the diagnostic did not retain the response reason or Retry-After value.

## Corrective changes

- Parse and preserve Spotify's structured 429 reason and Retry-After value.
- Retry a temporary 429 only after the complete Retry-After delay; never truncate it.
- Do not automatically retry `QUOTA_EXCEEDED`, long cooldowns, or exhausted retry budgets. Surface them as deferred rate-limit errors so the existing checkpoint/report path preserves work.
- Reuse the same authenticated GET helper for hierarchical track searches so every Spotify search path has consistent 429 handling.
- Serialize rebuild workflow runs under one concurrency group to prevent simultaneous albums from bursting the shared Spotify app/account.
- Add regression coverage for long Retry-After values and quota-vs-rate-limit behavior.

## Operational note

The queue remains paused until the corrected workflow is deployed and a deliberate recovery run is started. Do not interpret a successful research step as publication: validation, catalogue export, and Pages deployment must each succeed independently.
