# Repository file guide

This is the file-by-file map of the tracked repository. It is intended as the first stop when a maintainer or an AI assistant needs to understand where behavior, data, policy, and tests live.

**Maintenance rule:** when adding, removing, or repurposing a tracked file, update this guide in the same change. Keep implementation comments close to non-obvious logic; this inventory explains each file's responsibility and points to the deeper design documents.

## Repository map

| Path | Purpose |
|---|---|
| `.github/workflows/brian-discography-smoke.yml` | Manually triggered smoke check for availability/access to the specialist BRIAN discography source; records access status rather than importing restricted material. |
| `.github/workflows/data-refresh.yml` | Scheduled/manual catalog refresh orchestration: initializes the database, runs permitted source ingesters and enrichment, audits/merges/exports the catalog, persists refresh state, and triggers Pages deployment. |
| `.github/workflows/deploy.yml` | Builds and publishes the static React/Vite site to GitHub Pages; also runs the deployment-time data checks defined by the workflow. |
| `.github/workflows/test.yml` | Runs the Python test suite and frontend TypeScript/build validation on code changes. |
| `.github/workflows/validate-data.yml` | Validates exported catalog data and data-integrity expectations independently of the full deployment. |
| `.github/workflows/validate-groups.yml` | Checks group/person identity and group-credit display rules. |
| `.github/workflows/validate-search.yml` | Checks search-related frontend/data behavior. |
| `.github/workflows/wikipedia-source-discovery.yml` | Runs the explicit Wikipedia citation/source-discovery workflow and publishes its review outputs. |
| `.gitignore` | Excludes local environments, build output, credentials, raw downloads, and temporary build data from version control while retaining placeholder files. |
| `LICENSE` | License for this repository's project code; it does not grant rights to third-party metadata, artwork, audio, or other assets. |
| `README.md` | Project overview, current pipeline behavior, setup commands, data caveats, source policy entry points, and operator notes. |
| `data/README.md` | Explains curated seed inputs, schema, cache artifacts, and the generated public catalog boundary. |
| `data/brian-discography-seeds.txt` | Curated seed references used by the specialist BRIAN discography discovery/import tooling. |
| `data/schema.sql` | Canonical SQLite schema: people, groups, works, recordings, credits, releases, identifiers, source assertions, review decisions, and enrichment relationships. |
| `data/spotify-matches.json` | Persistent cache of Spotify match outcomes keyed to catalog recordings; allows refreshes to resume without repeating completed searches. |
| `data/wikipedia-album-seeds.txt` | Curated album/page seeds for Wikipedia album-metadata collection and citation research. |
| `docs/architecture.md` | High-level system architecture, pipeline boundaries, evidence principles, identity resolution, and key commands. |
| `docs/data-model.md` | Conceptual explanation of relational entities and how people, groups, works, recordings, credits, and release appearances relate. |
| `docs/jazz-discography-data-access-research.md` | Research notes on access routes, licensing, and availability for specialist jazz discography datasets and institutional sources. |
| `docs/metadata-field-hierarchy.md` | Field-by-field metadata source priorities and gap-filling strategy. |
| `docs/metadata-source-hierarchy.md` | Detailed policy for choosing sources per metadata field and distinguishing integrated sources from planned research leads. |
| `docs/related-discography-projects-and-identity-strategy.md` | Survey of related discography projects and implications for identity resolution and cross-catalog linking. |
| `docs/repository-file-guide.md` | This file: tracked-file inventory and maintenance map. |\n| `docs/research/catalog-refresh-history.md` | Structured timeline, historical workflow outcomes, scope-aware metrics ledger, evidence links, and unresolved questions for the catalog refresh/rebuild. |\n| `docs/research/conversation-capture-2026-12-26.md` | Preservation copy of the key findings from the 2026-12-26 ChatGPT investigation; secondary evidence only, with links to primary GitHub records. |
| `docs/sources-and-licensing.md` | Source inventory, licensing/redistribution boundaries, provenance requirements, and safe import order. |
| `docs/specialist-discography-ingestion.md` | Design and safety rules for specialist session-discography ingestion and candidate matching. |
| `docs/wikipedia-album-evidence-ingestion.md` | Policy and implementation notes for extracting Wikipedia album/track evidence without treating citations as verified session facts. |
| `docs/wikipedia-citation-source-audit.md` | Audit findings about citation quality, source leads, and evidence limitations in Wikipedia-derived metadata. |
| `docs/wikipedia-reference-discovery.md` | Workflow and methodology for discovering and queuing Wikipedia references for later source review. |
| `index.html` | Vite HTML entry point, document metadata, root mount element, and frontend module entry. |
| `package.json` | Node package metadata, React/Vite/TypeScript dependencies, and scripts for development, typecheck, build, and preview. |
| `requirements.txt` | Python runtime dependencies used by the catalog pipeline and source collectors. |
| `scripts/README.md` | Data-tool setup, importer/exporter usage, source-specific operational notes, and ingestion safety rules. |
| `scripts/__init__.py` | Marks the scripts directory as an importable Python package for module-based CLI execution and shared test imports. |
| `scripts/audit_catalog.py` | Produces a high-level catalog integrity/quality audit, surfacing missing or inconsistent recording metadata. |
| `scripts/audit_duplicate_candidates.py` | Builds a review queue of possible duplicate recordings; candidates are for human review, not automatic merges. |
| `scripts/audit_metadata_coverage.py` | Measures field-level metadata completeness and emits coverage reports used to prioritize source enrichment. |
| `scripts/audit_session_evidence.py` | Audits specialist session-evidence matches and reports matched, ambiguous, and unmatched evidence separately. |
| `scripts/audit_wikipedia_source_leads.py` | Audits Wikipedia-derived source leads and citation/evidence review status without promoting them automatically. |
| `scripts/collect_wikipedia_album_metadata.py` | Collects album and track metadata from Wikipedia pages/templates together with revision and citation context for review. |
| `scripts/discover_wikipedia_sources.py` | Discovers Wikipedia pages and references that may support missing album/track metadata; outputs research leads, not verified facts. |
| `scripts/enrich_wikidata.py` | Enriches known identities from Wikidata using external identifiers and preserves date precision and source evidence. |
| `scripts/export_site.py` | Converts the curated relational catalog into the JSON data contract consumed by the static React site. |
| `scripts/full-discogs-import.request` | Empty/manual request marker used to request the optional full Discogs import path in the refresh workflow. |
| `scripts/full-discogs-import.trigger` | Workflow trigger marker paired with the request file for the optional full Discogs import path; do not treat either marker as source data. |
| `scripts/import_recordings_csv.py` | Imports recording rows from CSV into the catalog/staging model, normalizing values and retaining source context. |
| `scripts/ingest_brian_discographies.py` | Imports specialist BRIAN session-discography evidence as reviewable candidates when the source is accessible and permitted. |
| `scripts/ingest_discogs.py` | Parses/loads permitted Discogs release data and conservatively links release tracks and candidate track credits to existing recordings. |
| `scripts/ingest_jazz_encyclopedia.py` | Adapter for Jazz Encyclopedia material; its production use remains gated by source rights and reuse permission. |
| `scripts/ingest_jtd.py` | Imports permitted Jazz Trio Database metadata, matching its recording/personnel subset to catalog recordings as sourced evidence. |
| `scripts/ingest_musicbrainz.py` | Imports the MusicBrainz seed-artist recording catalog and artist-credit/identifier data with pagination, checkpoints, and rate limiting. |
| `scripts/ingest_musicbrainz_jazz_tag.py` | Expands the catalog through paginated MusicBrainz jazz-tag recording discovery with resumable scan state. |
| `scripts/ingest_release_history.py` | Imports MusicBrainz release and release-track history so a recording can have multiple edition/album appearances. |
| `scripts/ingest_vinyl_standard.py` | Adapter for Vinyl Standard research data; bulk production ingestion is gated pending explicit reuse rights. |
| `scripts/ingest_wikipedia_album_metadata.py` | Converts collected Wikipedia album/track evidence into candidate catalog assertions with citation provenance and conservative matching. |
| `scripts/init_db.py` | Creates or initializes the local SQLite catalog from `data/schema.sql`. |
| `scripts/merge_catalog_exports.py` | Merges a fresh export with the prior catalog to retain previously known rows/fields when a refresh source is temporarily incomplete. |
| `scripts/merge_confirmed_duplicates.py` | Applies only explicitly confirmed duplicate decisions, preserving merge provenance and avoiding speculative fuzzy merges. |
| `scripts/metadata_source_policy.py` | Executable field-to-source priority registry used by metadata coverage/audit reporting. |
| `scripts/normalize.py` | Shared conservative normalization helpers for titles, names, durations, and candidate matching. |
| `scripts/parse_discogs.py` | Streams and parses Discogs release-dump XML into structured Jazz release/track metadata without retaining the entire dump in memory. |
| `scripts/spotify_match.py` | Matches catalog recordings to Spotify track metadata in bounded resumable batches; ambiguous matches remain review candidates. |
| `src/App.tsx` | Main React application: archive browsing, search/suggestions, filters, sorting, recording details, credits, release history, and Spotify player UI. |
| `src/data.ts` | Typed import boundary for the generated recording JSON; the JSON itself is produced by the Python exporter. |
| `src/main.tsx` | React application bootstrap: mounts `App` into the HTML root and loads global styles. |
| `src/recordings.json` | Generated static-site catalog payload. Do not hand-edit; regenerate with `scripts/export_site.py` and validate before committing. |
| `src/styles.css` | Global visual design tokens, layout, responsive behavior, and component styling for the archive interface. |
| `src/types.ts` | TypeScript contract for recordings, dates, credits, works, release appearances, artist identities, evidence, and Spotify state. |
| `tests/test_audit_catalog.py` | Regression tests for catalog audit findings and integrity rules. |
| `tests/test_audit_duplicate_candidates.py` | Tests duplicate-candidate generation and its conservative review-only behavior. |
| `tests/test_audit_metadata_coverage.py` | Tests field-level metadata coverage calculations and report output. |
| `tests/test_audit_session_evidence.py` | Tests specialist session-evidence audit classifications and output. |
| `tests/test_audit_wikipedia_source_leads.py` | Tests Wikipedia source-lead audit behavior and review-state reporting. |
| `tests/test_brian_discography_ingestion.py` | Tests BRIAN importer parsing, candidate matching, and provenance/safety boundaries. |
| `tests/test_discogs_download.py` | Tests Discogs dump retrieval/streaming helpers and download failure handling. |
| `tests/test_discogs_matching.py` | Tests conservative Discogs release-track matching, metadata persistence, and candidate credit behavior. |
| `tests/test_discogs_parser.py` | Tests parsing of Discogs XML release, label, identifier, track, and credit structures. |
| `tests/test_discogs_related_jazz_styles.py` | Tests recognition and handling of relevant Discogs Jazz styles/tags. |
| `tests/test_export_site.py` | Tests the exported frontend JSON contract, field mapping, filtering, and metadata/evidence serialization. |
| `tests/test_ingest_release_history.py` | Tests release-history ingestion, release appearances, and date-precision handling. |
| `tests/test_ingest_wikipedia_album_metadata.py` | Tests the Wikipedia album metadata evidence importer and conservative track matching. |
| `tests/test_jazz_encyclopedia_ingestion.py` | Tests Jazz Encyclopedia adapter behavior and candidate/provenance handling. |
| `tests/test_jtd_import.py` | Tests Jazz Trio Database import parsing and matching behavior. |
| `tests/test_merge_catalog_exports.py` | Tests continuity-preserving merge of fresh and prior catalog exports. |
| `tests/test_merge_confirmed_duplicates.py` | Tests confirmed duplicate merge decisions and safeguards against unsupported merges. |
| `tests/test_musicbrainz_ingestion.py` | Tests MusicBrainz seed ingestion, paging/checkpoints, normalization, and API resilience. |
| `tests/test_musicbrainz_jazz_tag_ingestion.py` | Tests resumable MusicBrainz jazz-tag discovery and pagination behavior. |
| `tests/test_pipeline.py` | End-to-end/local pipeline regression tests across database initialization, ingestion, audits, and export. |
| `tests/test_spotify_match.py` | Tests Spotify matching, confidence thresholds, caching, and quota/error handling. |
| `tests/test_test_suite_hygiene.py` | AST-based guard that fails if a test class defines duplicate test method names and silently shadows earlier tests. |
| `tests/test_vinyl_standard_ingestion.py` | Tests Vinyl Standard adapter parsing and source-evidence safeguards. |
| `tests/test_wikidata_enrichment.py` | Tests Wikidata identity enrichment, date precision, and conflict/provenance preservation. |
| `tests/test_wikipedia_album_metadata.py` | Tests Wikipedia album/track metadata extraction and citation-context parsing. |
| `tests/test_wikipedia_album_metadata_ingestion.py` | Tests ingestion/matching of extracted Wikipedia album and track evidence into candidate assertions. |
| `tests/test_wikipedia_source_discovery.py` | Tests Wikipedia source discovery, reference extraction, and research-lead output. |
| `tsconfig.app.json` | TypeScript compiler settings for the browser application source. |
| `tsconfig.json` | Root TypeScript project references/configuration used by build and typecheck commands. |
| `vite.config.ts` | Vite configuration, including the React plugin and frontend development/build behavior. |

## How to trace a change

- **A field is missing or wrong:** start with `docs/metadata-source-hierarchy.md`, `scripts/metadata_source_policy.py`, the relevant ingester, then its matching `tests/test_*.py` and `scripts/audit_metadata_coverage.py`.
- **A recording or personnel identity looks wrong:** read `docs/data-model.md` and `docs/architecture.md`; inspect the source assertions and duplicate-candidate/confirmed-merge tooling before changing canonical identity.
- **A release appearance or “first album” claim looks wrong:** follow `scripts/ingest_release_history.py` → `scripts/export_site.py` → `src/types.ts` → `src/App.tsx`; preserve year/month/day precision and avoid claiming chronology when date intervals overlap.
- **The public interface is wrong:** inspect `src/App.tsx`, `src/types.ts`, `src/styles.css`, and the relevant data-export tests.
- **A scheduled job fails:** inspect the matching file in `.github/workflows/`, then the invoked script and its tests. Keep licensing gates and API pacing intact.
- **A source or dataset is proposed:** review `docs/sources-and-licensing.md` before writing an importer. Attribution alone is not permission to republish.

## Documentation expectations for new files

1. Every new Python module starts with a module docstring describing its purpose, inputs, outputs, side effects, and CLI entry point (if any).
2. Every workflow has a top-level comment explaining its trigger, concurrency, major stages, secrets/permissions, and outputs.
3. Every data file is identified as curated input, generated output, persistent cache/state, or schema. Generated data must name its generating script.
4. Every non-obvious public TypeScript type or complex UI/data transformation gets a short explanatory comment or a link to the relevant design document.
5. Tests explain unusual fixtures and the invariant being protected; test names should be unique within their class.
6. Update this inventory and the relevant deeper design document in the same pull request.
