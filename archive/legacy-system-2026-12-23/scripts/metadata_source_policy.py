"""Field-specific source order for the jazz recording catalogue.

The order is operational: query low-friction structured sources first, then
article/label sources, then specialist sessionographies and archival references.
A source can only assert fields it actually contains; a source outage is not a
no-result and must never suppress later retries.
"""

SOURCE_STATUS = {
    "musicbrainz-core": {"name": "MusicBrainz Web Service v2", "status": "integrated"},
    "wikipedia-article-sections": {"name": "Wikipedia article sections and citations", "status": "integrated"},
    "official-label-site": {"name": "Official label catalogue/editorial archive", "status": "partial"},
    "official-artist-site": {"name": "Official artist/estate archive", "status": "partial"},
    "jazzdisco-sessionography": {"name": "Jazzdisco sessionographies", "status": "partial"},
    "rudy-van-gelder-discography": {"name": "Rudy Van Gelder Discography", "status": "partial"},
    "original-liner-notes": {"name": "Original album liner notes and archival booklets", "status": "planned"},
    "discogs-data-dump": {"name": "Discogs release database", "status": "integrated"},
    "wikidata-structured-data": {"name": "Wikidata structured biographies", "status": "integrated"},
    "spotify": {"name": "Spotify public track metadata", "status": "integrated"},
    "rights-database": {"name": "Publisher and performing-rights databases", "status": "planned"},
    "official-biography": {"name": "Official artist/estate biographies", "status": "partial"},
    "milesdavis-official": {"name": "Miles Davis official archive", "status": "partial"},
    "qobuz-liner-notes": {"name": "Columbia liner notes reproduced by Qobuz", "status": "partial"},
    "time-out-booklet": {"name": "Alfred Music Time Out 50th Anniversary booklet", "status": "partial"},
    "blue-note-official": {"name": "Blue Note official album features and catalog", "status": "partial"},
    "blue-note-catalog-pdf": {"name": "Blue Note Records archival 4000-series catalogue", "status": "partial"},
    "sony-music-official": {"name": "Sony Music Legacy Edition catalog", "status": "partial"},
    "editorial-review": {"name": "Editorially reviewed classification", "status": "planned"},
}

# Each list is ordered. MusicBrainz is first wherever its entity model can
# contribute; lower tiers fill only the fields it does not actually provide.
FIELD_SOURCE_PRIORITY = {
    "recordingIdentity": [
        "musicbrainz-core", "wikipedia-article-sections",
        "qobuz-liner-notes", "official-label-site",
        "jazzdisco-sessionography", "rudy-van-gelder-discography",
        "original-liner-notes",
    ],
    "compositionIdentity": [
        "musicbrainz-core", "wikipedia-article-sections",
        "official-label-site", "rights-database", "original-liner-notes",
    ],
    "recordingDate": [
        "musicbrainz-core", "wikipedia-article-sections",
        "official-artist-site", "milesdavis-official", "time-out-booklet",
        "official-label-site", "jazzdisco-sessionography",
        "rudy-van-gelder-discography", "original-liner-notes",
    ],
    "recordingLocation": [
        "musicbrainz-core", "wikipedia-article-sections",
        "official-artist-site", "official-label-site",
        "jazzdisco-sessionography", "rudy-van-gelder-discography",
        "original-liner-notes",
    ],
    "recordingVenueOrStudio": [
        "musicbrainz-core", "wikipedia-article-sections",
        "official-artist-site", "official-label-site",
        "jazzdisco-sessionography", "rudy-van-gelder-discography",
        "original-liner-notes",
    ],
    "performerCredits": [
        "musicbrainz-core", "wikipedia-article-sections",
        "qobuz-liner-notes", "official-label-site", "official-artist-site",
        "milesdavis-official", "blue-note-official",
        "jazzdisco-sessionography", "rudy-van-gelder-discography",
        "original-liner-notes", "discogs-data-dump",
    ],
    "instrumentCredits": [
        "musicbrainz-core", "wikipedia-article-sections",
        "official-label-site", "jazzdisco-sessionography",
        "rudy-van-gelder-discography", "original-liner-notes",
        "discogs-data-dump",
    ],
    "duration": [
        "musicbrainz-core", "wikipedia-article-sections",
        "sony-music-official", "official-label-site", "discogs-data-dump", "spotify",
    ],
    "composerCredits": [
        "musicbrainz-core", "wikipedia-article-sections",
        "blue-note-official", "official-label-site", "rights-database",
        "original-liner-notes", "discogs-data-dump",
    ],
    "lyricistCredits": [
        "musicbrainz-core", "wikipedia-article-sections",
        "rights-database", "official-label-site",
        "original-liner-notes", "discogs-data-dump",
    ],
    "releaseAppearances": [
        "musicbrainz-core", "discogs-data-dump", "official-label-site",
    ],
    "releaseDate": [
        "musicbrainz-core", "wikipedia-article-sections",
        "discogs-data-dump", "official-label-site", "blue-note-catalog-pdf",
    ],
    "label": [
        "musicbrainz-core", "wikipedia-article-sections",
        "discogs-data-dump", "official-label-site", "blue-note-catalog-pdf",
    ],
    "catalogNumber": [
        "musicbrainz-core", "wikipedia-article-sections",
        "discogs-data-dump", "official-label-site", "blue-note-catalog-pdf",
    ],
    "format": [
        "musicbrainz-core", "discogs-data-dump", "official-label-site", "blue-note-catalog-pdf",
    ],
    "country": [
        "musicbrainz-core", "discogs-data-dump", "official-label-site", "blue-note-catalog-pdf",
    ],
    "personIdentity": [
        "musicbrainz-core", "wikidata-structured-data", "official-biography",
    ],
    "personLifeDates": [
        "musicbrainz-core", "wikidata-structured-data", "official-biography",
    ],
    "spotifyMatch": ["spotify"],
}


def source_priority(field: str) -> list[dict]:
    """Return the ordered, honest source status for one field."""
    return [
        {"sourceId": source_id, **SOURCE_STATUS[source_id]}
        for source_id in FIELD_SOURCE_PRIORITY.get(field, [])
    ]


def next_sources(field: str, checked_source_ids: set[str] | None = None) -> list[dict]:
    """Return not-yet-checked sources in their field-specific priority order."""
    checked = checked_source_ids or set()
    return [
        source for source in source_priority(field)
        if source["sourceId"] not in checked
    ]
