# Wikipedia reference discovery

The source-discovery pass treats Wikipedia album pages as maps to underlying evidence, not as a bulk metadata authority.

## What it captures

`scripts/discover_wikipedia_sources.py` queries the English Wikipedia MediaWiki API (not page HTML) and emits one JSONL research record per page. It preserves:

- page title, page ID, revision ID, retrieval timestamp, and canonical page URL;
- section identifiers;
- reference text and named-reference reuse;
- URLs found inside citations, citation template fields when recognizable, and all external links;
- lightweight source-family classification (Tom Lord TJD, Jazz Discography Project, Discogs, MusicBrainz, AllMusic, JazzDisco, Archive.org, WorldCat, Google Books, and likely label/artist sources).

This is a discovery artifact only. It does not write to the catalog, create source assertions, or promote facts. Classification is heuristic and must be reviewed.

## Run

Provide page titles as arguments:

```bash
python scripts/discover_wikipedia_sources.py "Kind of Blue" "A Love Supreme" --output wikipedia-source-leads.jsonl
```

Or provide one title per line:

```bash
python scripts/discover_wikipedia_sources.py --input album-pages.txt --output wikipedia-source-leads.jsonl
```

The client identifies itself, uses the MediaWiki API, and waits one second between requests by default. Do not use this to crawl Wikipedia indiscriminately; target albums with meaningful metadata gaps and known MusicBrainz/Discogs release links.

## Review and follow-through

For each useful citation, a later enrichment stage should resolve the original source and capture the exact page, edition, page number, table/section, track, or session locator. It should then create a *candidate* field-level assertion only when the evidence actually supports that field and scope.

Priority research targets include session date, studio/venue/location, track-specific personnel and instruments, composer/lyricist, tracklist, and duration. Keep release-edition dates separate from recording/session dates. Album-wide personnel are not track-specific evidence unless the source explicitly scopes them.

## Source leads to prioritize

- Tom Lord's *The Jazz Discography* and its bibliography;
- Michael Fitzgerald's Jazz Discography Project;
- artist- and label-specific discographies;
- original liner notes, reissue booklets, label catalogues, and institutional archives;
- specialist books and periodicals cited by album pages.

## Licensing and access

Citation extraction does not grant rights to copy the cited works. Respect the terms and copyright of each source. For proprietary resources, use authorized access and only retain the minimum factual assertions and provenance permitted by the applicable terms.


## Automated batch run

A GitHub Actions workflow, `Discover Wikipedia album sources`, runs the initial curated seed list in `data/wikipedia-album-seeds.txt` and uploads a 30-day JSONL artifact. It runs on a narrowly scoped push to `main` when the seed list, discovery script, or workflow changes, and can also be started with `workflow_dispatch`. It is separate from the catalog database importer and only creates a citation-discovery artifact; it may run alongside a catalog refresh when the same source files change. The structured album/track collector and release matcher run inside the catalog refresh after release-history ingestion. The first citation inventory has already completed successfully. The seed list is a smoke-test starting point; subsequent targets should be selected from the field-level gap audit, not from popularity alone.


## Structured album metadata and conservative matching

The citation-discovery artifact is now complemented by a structured album/track collector and a release-edition evidence matcher. See [Wikipedia album evidence ingestion](wikipedia-album-evidence-ingestion.md) for field scope, matching rules, attribution, and review policy. The catalog refresh collects the structured page data after release-history ingestion and publishes candidate-only review artifacts.


The first crawl's source-family and domain findings are documented in [Wikipedia citation source audit](wikipedia-citation-source-audit.md). The source-discovery workflow now generates an aggregated domain/category inventory artifact as well as the raw citation JSONL.

## Multilingual source discovery

The citation-discovery tool accepts either a page title (using `--lang`, default `en`) or a full Wikipedia article URL such as an Italian or German page. Its source-page seed list is `data/wikipedia-source-page-seeds.txt`; the structured album metadata collector continues to use the separate English-only `data/wikipedia-album-seeds.txt`.

The multilingual seed list now includes direct references to Tom Lord's TJD, JazzDiscography.com leader entries, and JazzDisco.org discographies. See [the citation source audit](wikipedia-citation-source-audit.md) for the specific examples and their metadata relevance.
