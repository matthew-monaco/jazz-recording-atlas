"""Field-specific metadata source priorities for gap-driven collection.

Only sources marked integrated are currently wired into the automated pipeline.
Planned sources are explicit targets, not claims of existing integration.
"""

SOURCE_STATUS = {
    "musicbrainz-core": {"name": "MusicBrainz", "status": "integrated"},
    "wikipedia-article-sections": {"name": "Wikipedia article sections and cited references", "status": "integrated"},
    "jazzdisco-sessionography": {"name": "Jazzdisco sessionographies", "status": "planned"},
    "rudy-van-gelder-discography": {"name": "Rudy Van Gelder Discography", "status": "planned"},
    "original-liner-notes": {"name": "Original album liner notes and archival booklets", "status": "planned"},
    "jazz-trio-database": {"name": "Jazz Trio Database", "status": "integrated"},
    "discogs-data-dump": {"name": "Discogs", "status": "integrated"},
    "wikidata-structured-data": {"name": "Wikidata", "status": "integrated"},
    "spotify": {"name": "Spotify", "status": "integrated"},
    "sessionography": {"name": "Specialist sessionographies", "status": "planned"},
    "liner-notes": {"name": "Original liner notes and session documentation", "status": "planned"},
    "label-catalogue": {"name": "Official label catalogues and archives", "status": "planned"},
    "rights-database": {"name": "Publisher and performing-rights databases", "status": "planned"},
    "official-biography": {"name": "Official artist, estate, and label biographies", "status": "planned"},
    "editorial-review": {"name": "Editorially reviewed classification", "status": "planned"},
}

# Ordered per field. A source is included only when it can credibly assert that
# field; in particular Discogs release dates are not recording-session dates.
FIELD_SOURCE_PRIORITY = {
    "recordingDate": [
        "jazz-trio-database", "musicbrainz-core", "wikipedia-article-sections",
        "jazzdisco-sessionography", "rudy-van-gelder-discography", "original-liner-notes",
    ],
    "recordingLocation": [
        "jazz-trio-database", "wikipedia-article-sections", "jazzdisco-sessionography",
        "rudy-van-gelder-discography", "original-liner-notes", "label-catalogue",
    ],
    "recordingVenueOrStudio": [
        "jazz-trio-database", "sessionography", "liner-notes", "label-catalogue",
    ],
    "performerCredits": [
        "jazz-trio-database", "wikipedia-article-sections", "jazzdisco-sessionography",
        "rudy-van-gelder-discography", "original-liner-notes", "discogs-data-dump",
    ],
    "instrumentCredits": [
        "jazz-trio-database", "sessionography", "liner-notes", "discogs-data-dump",
    ],
    "duration": ["musicbrainz-core", "discogs-data-dump", "spotify"],
    "composerCredits": [
        "musicbrainz-core", "rights-database", "liner-notes", "discogs-data-dump",
    ],
    "lyricistCredits": [
        "musicbrainz-core", "rights-database", "liner-notes", "discogs-data-dump",
    ],
    "releaseAppearances": ["musicbrainz-core", "discogs-data-dump", "label-catalogue"],
    "releaseDate": ["musicbrainz-core", "discogs-data-dump", "label-catalogue"],
    "label": ["musicbrainz-core", "discogs-data-dump", "label-catalogue"],
    "catalogNumber": ["musicbrainz-core", "discogs-data-dump", "label-catalogue"],
    "format": ["musicbrainz-core", "discogs-data-dump", "label-catalogue"],
    "country": ["musicbrainz-core", "discogs-data-dump", "label-catalogue"],
    "genres": ["musicbrainz-core", "discogs-data-dump", "editorial-review"],
    "personIdentity": ["musicbrainz-core", "wikidata-structured-data", "official-biography"],
    "spotifyMatch": ["spotify"],
}


def source_priority(field: str) -> list[dict]:
    """Return ordered source metadata for one field."""
    if field not in FIELD_SOURCE_PRIORITY:
        return []
    return [
        {"sourceId": source_id, **SOURCE_STATUS[source_id]}
        for source_id in FIELD_SOURCE_PRIORITY[field]
    ]


def next_sources(field: str, checked_source_ids: set[str] | None = None) -> list[dict]:
    """Return sources not yet checked, preserving field-specific priority."""
    checked = checked_source_ids or set()
    return [
        source for source in source_priority(field)
        if source["sourceId"] not in checked
    ]
