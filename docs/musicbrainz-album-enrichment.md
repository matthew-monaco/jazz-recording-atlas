# Album bundle relationship enrichment

Run after release JSONL normalization and entity graph staging:

    python scripts/enrich_musicbrainz_album_bundles.py \
      --albums data/staging/musicbrainz-release-review.jsonl \
      --entity-database data/staging/musicbrainz-entities.sqlite \
      --canonical-index data/staging/musicbrainz-canonical.sqlite \
      --output data/staging/musicbrainz-album-review-enriched.jsonl

For each release bundle this joins release-group entity details, canonical representative release ID, recording-to-work relationships from either side, and direct recording↔artist personnel relationship assertions. Work artist relationships are retained as claims with type, direction and attributes.

No work artist relation is automatically converted into a composer or lyricist credit, and no artist-level instrument relation is automatically asserted as a performance on a track. Direct recording↔artist relationships are track-specific evidence candidates; their semantics still require relationship-type adjudication. The output remains a review artifact, not publishable catalogue data.
