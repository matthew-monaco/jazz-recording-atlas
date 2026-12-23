import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.build_pilot_catalog import (
    artist_credit_matches,
    choose_release,
    import_manifest_composer_override,
    import_manifest_duration_override,
    import_manifest_session_personnel,
    ensure_provisional_recording,
    ensure_recording,
    import_original_release_track,
    musicbrainz_unlisted_track_overrides_are_valid,
    pinned_original_release_with_verified_gap_is_usable,
    map_release_tracks_to_manifest,
    find_recording,
    live_release_title,
    lookup_entity,
    norm,
    original_release_metadata_score,
    original_release_external_metadata_is_documented,
    pinned_reference_release_is_usable,
    release_tracks,
    release_track_duration_ms,
    release_title_matches,
    release_title_matches,
)


class FakeClient:
    max_retries = 0
    pause = 0
    last_request = 0

    class Response:
        status_code = 200
        def __init__(self, payload):
            self.payload = payload
        def json(self):
            return self.payload
        def raise_for_status(self):
            return None

    class Session:
        def __init__(self, payload):
            self.payload = payload
        def get(self, *args, **kwargs):
            return FakeClient.Response(self.payload)

    def __init__(self, payload):
        self.payload = payload
        self.query = None
        self.session = self.Session(payload)

    def _retry_after(self, response):
        return None

    def get(self, entity, params):
        self.query = (entity, params)
        return self.payload


class PilotCatalogTests(unittest.TestCase):
    def test_speak_no_evil_recovery_manifest_declares_exact_recording_count(self):
        manifest = json.loads(Path("data/album-pipeline/batch-0189.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["expected_track_count"], 6)
        self.assertEqual(
            manifest["expected_track_count"],
            sum(len(album["tracks"]) for album in manifest["albums"]),
        )
        self.assertTrue(manifest["recording_unit"].strip())


    def test_external_original_issue_metadata_fills_missing_fields_but_never_overrides_conflicts(self):
        album = {
            "original_release": {
                "release_year": 1957, "country": "US", "label": "Contemporary",
                "catalog_number": "C 3532", "format": '12" Vinyl',
            },
            "original_release_evidence": {
                "source_id": "musicbrainz-contemporary-label",
                "source_name": "MusicBrainz Contemporary label discography",
                "source_type": "database",
                "source_url": "https://musicbrainz.org/label/a702ae5b-d3c5-48dc-88ff-68c4670d3a77",
                "source_locator": "Meets The Rhythm Section (mono), US 1957, C 3532",
            },
        }
        missing_fields = {"date": None, "country": None, "label-info": [], "media": []}
        self.assertTrue(original_release_external_metadata_is_documented(album, missing_fields))
        conflicting_catalog = {
            **missing_fields,
            "label-info": [{"label": {"name": "Contemporary"}, "catalog-number": "C 3531"}],
        }
        self.assertFalse(original_release_external_metadata_is_documented(album, conflicting_catalog))
        incomplete_evidence = {**album, "original_release_evidence": {"source_url": "https://example.org"}}
        self.assertFalse(original_release_external_metadata_is_documented(incomplete_evidence, missing_fields))

    def test_pinned_original_release_accepts_sourced_issue_metadata_when_mb_omits_it(self):
        album = {
            "album": "Art Pepper Meets the Rhythm Section",
            "artist": "Art Pepper",
            "release_year": 1957,
            "musicbrainz_release_id": "pinned",
            "musicbrainz_release_is_original": True,
            "musicbrainz_release_title_aliases": ["Meets The Rhythm Section (mono)"],
            "original_release": {
                "release_year": 1957, "country": "US", "label": "Contemporary",
                "catalog_number": "C 3532", "format": '12" Vinyl',
            },
            "original_release_evidence": {
                "source_id": "musicbrainz-contemporary-label",
                "source_name": "MusicBrainz Contemporary label discography",
                "source_type": "database",
                "source_url": "https://musicbrainz.org/label/a702ae5b-d3c5-48dc-88ff-68c4670d3a77",
                "source_locator": "Meets The Rhythm Section (mono), US 1957, C 3532",
            },
            "tracks": ["You'd Be So Nice to Come Home To", "Red Pepper Blues"],
        }
        detail = {
            "id": "pinned", "title": "Meets The Rhythm Section (mono)",
            "artist-credit": [{"name": "Art Pepper"}],
            "media": [{"tracks": [
                {"position": 1, "title": "You'd Be So Nice to Come Home To"},
                {"position": 2, "title": "Red Pepper Blues"},
            ]}],
        }
        self.assertEqual(choose_release(FakeClient(detail), album)["id"], "pinned")

    def test_pinned_reissue_can_supply_tracklist_only_when_original_edition_is_documented(self):
        album = {
            "album": "Speak No Evil",
            "tracks": ["Witch Hunt", "Wild Flower", "Speak No Evil"],
            "musicbrainz_release_is_original": False,
            "source_page": "https://www.jazzdisco.org/wayne-shorter/catalog/",
            "original_release": {
                "release_year": 1966,
                "catalog_number": "BLP 4194",
                "label": "Blue Note",
                "format": "12\" Vinyl",
            },
        }
        detail = {"id": "reissue-id", "date": "1987"}
        self.assertTrue(pinned_reference_release_is_usable(
            detail, album, "reissue-id", True, True, 3, []
        ))
        self.assertFalse(pinned_reference_release_is_usable(
            detail, album, "reissue-id", True, True, 2, []
        ))
        self.assertFalse(pinned_reference_release_is_usable(
            detail, album, "reissue-id", True, False, 3, []
        ))
        incomplete = {**album, "original_release": {"release_year": 1966}}
        self.assertFalse(pinned_reference_release_is_usable(
            detail, incomplete, "reissue-id", True, True, 3, []
        ))



    def test_release_track_mapping_uses_only_explicit_manifest_aliases(self):
        album = {"tracks": ["Mister Walker"], "track_title_aliases": {"Mister Walker": ["Mr. Walker"]}}
        rows = [{"title": "Mr. Walker", "recording": {"id": "recording-mr-walker"}}]
        mapped = map_release_tracks_to_manifest(rows, album)
        self.assertEqual(mapped["mister walker"]["recording"]["id"], "recording-mr-walker")
        unrelated = map_release_tracks_to_manifest(
            [{"title": "Mr. Walker (Live)", "recording": {"id": "unrelated"}}], album
        )
        self.assertEqual(unrelated, {})

    def test_unlisted_musicbrainz_track_requires_complete_independent_evidence(self):
        album = {
            "tracks": ["A", "Mister Walker"],
            "duration_overrides": {"Mister Walker": {"duration_ms": 268000}},
            "composer_overrides": {"Mister Walker": {"composer": "Wes Montgomery"}},
            "session_personnel_by_track": {"Mister Walker": {"personnel": [{"name": "Wes Montgomery", "instrument": "guitar"}]}},
            "musicbrainz_unlisted_track_overrides": {
                "Mister Walker": {
                    "source_id": "jazzmusicarchives-wes",
                    "source_url": "https://www.jazzmusicarchives.com/album/wes-montgomery/the-incredible-jazz-guitar-of-wes-montgomery",
                    "source_locator": "Original Riverside RLP 12-320, Side B, track 3",
                    "track_number": 2,
                    "duration_ms": 268000,
                }
            },
        }
        self.assertTrue(musicbrainz_unlisted_track_overrides_are_valid(album, ["Mister Walker"]))
        missing_personnel = {**album, "session_personnel_by_track": {}}
        self.assertFalse(musicbrainz_unlisted_track_overrides_are_valid(missing_personnel, ["Mister Walker"]))
        wrong_position = {**album, "musicbrainz_unlisted_track_overrides": {
            "Mister Walker": {**album["musicbrainz_unlisted_track_overrides"]["Mister Walker"], "track_number": 1}
        }}
        self.assertFalse(musicbrainz_unlisted_track_overrides_are_valid(wrong_position, ["Mister Walker"]))
        self.assertFalse(musicbrainz_unlisted_track_overrides_are_valid(album, ["A", "Mister Walker"]))

    def test_choose_release_checks_year_before_evidence_gated_original_gap(self):
        album = {
            "album": "Outward Bound", "artist": "Eric Dolphy", "release_year": 1960,
            "musicbrainz_release_id": "pinned", "musicbrainz_release_is_original": True,
            "original_release": {"release_year": 1960, "country": "US", "label": "New Jazz",
                "catalog_number": "NJLP 8236", "format": '12" Vinyl'},
            "tracks": ["G.W.", "On Green Dolphin Street", "Les", "245", "Glad to Be Unhappy", "Miss Toni"],
            "duration_overrides": {"On Green Dolphin Street": {"duration_ms": 344000}},
            "composer_overrides": {"On Green Dolphin Street": [
                {"composer": "Bronislaw Kaper", "source_id": "credits", "source_name": "Credits",
                 "source_url": "https://example.org/credits", "source_locator": "Composer"}]},
            "session_personnel_by_track": {"On Green Dolphin Street": {"personnel": [{"name": "Eric Dolphy", "instrument": "bass clarinet"}]}},
            "musicbrainz_unlisted_track_overrides": {"On Green Dolphin Street": {
                "source_id": "official", "source_url": "https://example.org/official",
                "source_locator": "track 2", "track_number": 2, "duration_ms": 344000}},
        }
        detail = {
            "id": "pinned", "title": "Outward Bound", "date": "1960", "country": "US",
            "artist-credit": [{"name": "Eric Dolphy"}],
            "label-info": [{"label": {"name": "New Jazz"}, "catalog-number": "NJLP 8236"}],
            "media": [{"format": '12" Vinyl', "tracks": [
                {"position": 1, "title": "G.W."}, {"position": 3, "title": "Les"},
                {"position": 4, "title": "245"}, {"position": 5, "title": "Glad to Be Unhappy"},
                {"position": 6, "title": "Miss Toni"}]}],
        }
        self.assertEqual(choose_release(FakeClient(detail), album)["id"], "pinned")

    def test_original_edition_gap_requires_exact_edition_and_complete_independent_evidence(self):
        album = {
            "album": "Outward Bound",
            "tracks": ["G.W.", "On Green Dolphin Street"],
            "release_year": 1960,
            "musicbrainz_release_is_original": True,
            "original_release": {
                "release_year": 1960, "country": "US", "label": "New Jazz",
                "catalog_number": "NJLP 8236", "format": '12" Vinyl',
            },
            "duration_overrides": {"On Green Dolphin Street": {"duration_ms": 344000}},
            "composer_overrides": {"On Green Dolphin Street": [
                {"composer": "Bronislaw Kaper", "source_id": "credits", "source_name": "Credits",
                 "source_url": "https://example.org/credits", "source_locator": "Composer"},
            ]},
            "session_personnel_by_track": {"On Green Dolphin Street": {"personnel": [{"name": "Eric Dolphy", "instrument": "bass clarinet"}]}},
            "musicbrainz_unlisted_track_overrides": {"On Green Dolphin Street": {
                "source_id": "official", "source_url": "https://example.org/official",
                "source_locator": "Outward Bound track 2", "track_number": 2, "duration_ms": 344000,
            }},
        }
        detail = {
            "id": "pinned", "date": "1960", "country": "US",
            "label-info": [{"label": {"name": "New Jazz"}, "catalog-number": "NJLP 8236"}],
            "media": [{"format": '12" Vinyl'}],
        }
        self.assertTrue(pinned_original_release_with_verified_gap_is_usable(
            detail, album, "pinned", True, True, True, ["On Green Dolphin Street"]
        ))
        wrong_catalog = {**detail, "label-info": [{"label": {"name": "New Jazz"}, "catalog-number": "NJLP 9999"}]}
        self.assertFalse(pinned_original_release_with_verified_gap_is_usable(
            wrong_catalog, album, "pinned", True, True, True, ["On Green Dolphin Street"]
        ))
        no_personnel = {**album, "session_personnel_by_track": {}}
        self.assertFalse(pinned_original_release_with_verified_gap_is_usable(
            detail, no_personnel, "pinned", True, True, True, ["On Green Dolphin Street"]
        ))

    def test_provisional_recording_uses_independent_track_slot_source(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,source_type TEXT,url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE recording(id TEXT PRIMARY KEY,canonical_title TEXT,duration_ms INTEGER,review_status TEXT,notes TEXT);
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,field_name TEXT,
                asserted_value TEXT,source_id TEXT REFERENCES source(id),source_url TEXT,source_locator TEXT,
                confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        source = {
            "source_id": "jazzmusicarchives-wes",
            "source_name": "Jazz Music Archives — Wes Montgomery",
            "source_type": "discography",
            "source_url": "https://www.jazzmusicarchives.com/album/wes-montgomery/the-incredible-jazz-guitar-of-wes-montgomery",
            "source_locator": "Original Riverside RLP 12-320, Side B, track 3",
        }
        rid = ensure_provisional_recording(
            db, {"album": "The Incredible Jazz Guitar", "source_page": source["source_url"]},
            {"id": "musicbrainz-release-id"}, "Mister Walker", 7, "original-release-id", source
        )
        self.assertEqual(db.execute("SELECT review_status FROM recording WHERE id=?", (rid,)).fetchone()[0], "needs_review")
        assertion = db.execute("SELECT source_id,source_url,source_locator,assertion_status FROM source_assertion").fetchone()
        self.assertEqual(tuple(assertion), ("jazzmusicarchives-wes", source["source_url"], source["source_locator"], "candidate"))

    def test_original_release_tracklist_uses_separate_tracklist_source(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,source_type TEXT,url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE release(id TEXT PRIMARY KEY);
            CREATE TABLE recording(id TEXT PRIMARY KEY);
            CREATE TABLE release_track(id TEXT PRIMARY KEY,release_id TEXT REFERENCES release(id),
                recording_id TEXT REFERENCES recording(id),disc_number INTEGER,track_number INTEGER,
                track_title TEXT,duration_ms INTEGER,UNIQUE(release_id,disc_number,track_number));
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,field_name TEXT,
                asserted_value TEXT,source_id TEXT REFERENCES source(id),source_url TEXT,source_locator TEXT,
                confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        db.execute("INSERT INTO release(id) VALUES('original-release')")
        db.execute("INSERT INTO recording(id) VALUES('recording-1')")
        metadata_source = {
            "source_id": "musicbrainz-contemporary-label",
            "source_name": "MusicBrainz Contemporary label discography",
            "source_type": "database",
            "source_url": "https://musicbrainz.org/label/a702ae5b-d3c5-48dc-88ff-68c4670d3a77",
            "source_locator": "Meets The Rhythm Section (mono), US 1957, C 3532",
            "confidence": "high",
            "status": "verified",
        }
        tracklist_source = {
            "source_id": "musicbrainz-art-pepper-original-tracklist",
            "source_name": "MusicBrainz Art Pepper original release tracklist",
            "source_type": "database",
            "source_url": "https://musicbrainz.org/release/54f00402-27b4-4a32-9097-53139d390a1a",
            "source_locator": "Original mono release media, track 1",
            "status": "verified",
            "confidence": "high",
        }
        import_original_release_track(
            db,
            {"album": "Art Pepper Meets the Rhythm Section",
             "original_release": metadata_source,
             "tracklist_source": tracklist_source,
             "source_page": metadata_source["source_url"]},
            "original-release", "recording-1", "You'd Be So Nice to Come Home To", 1, 325000,
        )
        assertion = db.execute(
            "SELECT source_id,source_url,source_locator,assertion_status FROM source_assertion"
        ).fetchone()
        self.assertEqual(tuple(assertion), (
            "musicbrainz-art-pepper-original-tracklist",
            tracklist_source["source_url"],
            tracklist_source["source_locator"],
            "accepted",
        ))

    def test_original_release_tracklist_is_built_from_manifest_order(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,source_type TEXT,url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE release(id TEXT PRIMARY KEY);
            CREATE TABLE recording(id TEXT PRIMARY KEY);
            CREATE TABLE release_track(id TEXT PRIMARY KEY,release_id TEXT REFERENCES release(id),
                recording_id TEXT REFERENCES recording(id),disc_number INTEGER,track_number INTEGER,
                track_title TEXT,duration_ms INTEGER,UNIQUE(release_id,disc_number,track_number));
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,field_name TEXT,
                asserted_value TEXT,source_id TEXT REFERENCES source(id),source_url TEXT,source_locator TEXT,
                confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        db.execute("INSERT INTO release(id) VALUES('original-release')")
        db.execute("INSERT INTO recording(id) VALUES('provisional-recording')")
        source = {
            "source_id": "jazzmusicarchives-wes",
            "source_name": "Jazz Music Archives — Wes Montgomery",
            "source_type": "discography",
            "source_url": "https://www.jazzmusicarchives.com/album/wes-montgomery/the-incredible-jazz-guitar-of-wes-montgomery",
            "source_locator": "Original Riverside RLP 12-320, Side B, track 3",
            "status": "accepted",
            "confidence": "high",
        }
        import_original_release_track(
            db, {"album": "The Incredible Jazz Guitar", "original_release": source,
                 "source_page": source["source_url"]},
            "original-release", "provisional-recording", "Mister Walker", 7, 268000, source
        )
        row = db.execute("SELECT recording_id,track_number,track_title,duration_ms FROM release_track").fetchone()
        self.assertEqual(tuple(row), ("provisional-recording", 7, "Mister Walker", 268000))
        self.assertEqual(db.execute("SELECT field_name,assertion_status FROM source_assertion").fetchone()[1], "accepted")

    def test_musicbrainz_release_entity_title_alias_is_explicitly_supported(self):
        self.assertTrue(release_title_matches(
            {"title": "Art Blakey and The Jazz Messengers"},
            {"album": "Moanin'", "musicbrainz_release_title_aliases": ["Art Blakey and The Jazz Messengers"]},
        ))

    def test_composite_artist_credit_matches_across_separate_credit_entries(self):
        credits = [
            {"name": "Art Blakey", "artist": {"name": "Art Blakey"}},
            {"name": "The Jazz Messengers", "artist": {"name": "The Jazz Messengers"}},
        ]
        self.assertTrue(artist_credit_matches(credits, "Art Blakey and the Jazz Messengers"))

    def test_artist_credit_matches_linked_canonical_name_when_credit_uses_alias(self):
        credits = [
            {"name": "Duke Ellington", "artist": {"name": "Duke Ellington"}},
            {"name": "Charlie Mingus", "artist": {"name": "Charles Mingus"}},
            {"name": "Max Roach", "artist": {"name": "Max Roach"}},
        ]
        self.assertTrue(
            artist_credit_matches(credits, "Duke Ellington, Charles Mingus, Max Roach")
        )

    def test_track_specific_composer_override_is_accepted_with_provenance(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,
                source_type TEXT CHECK(source_type IN('database','discography','publication','label_catalog','official_site','other')),
                url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE person(id TEXT PRIMARY KEY,canonical_name TEXT,musicbrainz_id TEXT);
            CREATE TABLE external_identifier(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,
                namespace TEXT,external_id TEXT,source_id TEXT REFERENCES source(id));
            CREATE TABLE musical_work(id TEXT PRIMARY KEY,canonical_title TEXT,work_type TEXT,notes TEXT);
            CREATE TABLE recording_work(recording_id TEXT,work_id TEXT,work_order INTEGER,relationship TEXT);
            CREATE TABLE work_credit(id TEXT PRIMARY KEY,work_id TEXT,person_id TEXT,role TEXT,source_status TEXT);
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,
                field_name TEXT,asserted_value TEXT,source_id TEXT REFERENCES source(id),source_url TEXT,source_locator TEXT,
                confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        album = {"album": "Study in Brown"}
        override = {
            "composer": "Clifford Brown",
            "composer_musicbrainz_id": "2a291f34-73cb-40c5-b721-eab1269c7ba8",
            "source_id": "boxset-booklet",
            "source_name": "Clifford Brown box-set booklet",
            "source_url": "https://example.org/booklet.pdf",
            "source_locator": "Disc 9, track 1",
            "source_type": "liner_notes",
        }
        db.execute("INSERT INTO source(id,name,source_type,url) VALUES(?,?,?,?)",
                   ("musicbrainz-core", "MusicBrainz Core", "database", "https://musicbrainz.org/"))
        import_manifest_composer_override(db, "recording-1", album, "Gerkin for Perkin", override)
        credit = db.execute("SELECT role,source_status FROM work_credit").fetchone()
        assertion = db.execute("SELECT source_id,assertion_status,source_locator FROM source_assertion").fetchone()
        composer_source = db.execute("SELECT id,source_type FROM source WHERE id='boxset-booklet'").fetchone()
        external_id_source = db.execute("SELECT source_id FROM external_identifier").fetchone()
        self.assertEqual(tuple(credit), ("composer", "verified"))
        self.assertEqual(tuple(assertion), ("boxset-booklet", "accepted", "Disc 9, track 1"))
        self.assertEqual(tuple(composer_source), ("boxset-booklet", "publication"))
        self.assertEqual(tuple(external_id_source), ("musicbrainz-core",))




    def test_duration_override_preserves_publication_source_type_and_provenance(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,
                source_type TEXT CHECK(source_type IN('database','discography','publication','label_catalog','official_site','other')),
                url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE recording(id TEXT PRIMARY KEY,duration_ms INTEGER);
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,
                field_name TEXT,asserted_value TEXT,source_id TEXT REFERENCES source(id),source_url TEXT,
                source_locator TEXT,confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        db.execute("INSERT INTO recording(id,duration_ms) VALUES('recording-1',0)")
        import_manifest_duration_override(db, "recording-1", {"album":"The All Seeing Eye"},
            "The All Seeing Eye", {
                "duration_ms": 632000,
                "source_id": "allmusic-all-seeing-eye",
                "source_name": "AllMusic — The All Seeing Eye track listing",
                "source_type": "publication",
                "source_url": "https://www.allmusic.com/album/the-all-seeing-eye-mw0000097755",
                "source_locator": "Track 1 — The All Seeing Eye",
            })
        self.assertEqual(db.execute("SELECT duration_ms FROM recording WHERE id='recording-1'").fetchone()[0], 632000)
        self.assertEqual(db.execute("SELECT source_type FROM source WHERE id='allmusic-all-seeing-eye'").fetchone()[0], "publication")
        self.assertEqual(db.execute("SELECT assertion_status FROM source_assertion").fetchone()[0], "accepted")

    def test_composer_override_imports_multiple_composer_and_lyricist_credits(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,
                source_type TEXT CHECK(source_type IN('database','discography','publication','label_catalog','official_site','other')),
                url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE person(id TEXT PRIMARY KEY,canonical_name TEXT,musicbrainz_id TEXT);
            CREATE TABLE external_identifier(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,
                namespace TEXT,external_id TEXT,source_id TEXT REFERENCES source(id));
            CREATE TABLE musical_work(id TEXT PRIMARY KEY,canonical_title TEXT,work_type TEXT,notes TEXT);
            CREATE TABLE recording_work(recording_id TEXT,work_id TEXT,work_order INTEGER,relationship TEXT);
            CREATE TABLE work_credit(id TEXT PRIMARY KEY,work_id TEXT,person_id TEXT,role TEXT,source_status TEXT);
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,
                field_name TEXT,asserted_value TEXT,source_id TEXT REFERENCES source(id),source_url TEXT,
                source_locator TEXT,confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        db.execute("INSERT INTO source(id,name,source_type,url) VALUES(?,?,?,?)",
                   ("musicbrainz-core", "MusicBrainz Core", "database", "https://musicbrainz.org/"))
        db.executemany(
            "INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,NULL)",
            [("existing-ira", "Ira Gershwin"), ("existing-dubose", "DuBose Heyward")],
        )
        source = {
            "source_id": "porgy-and-bess-qobuz-credits",
            "source_name": "Qobuz — Porgy and Bess (Mono Version) track credits",
            "source_type": "publication",
            "source_url": "https://www.qobuz.com/au-en/album/porgy-and-bess-mono-version-miles-davis/0886446473086",
            "source_locator": "Track 1 — Buzzard Song; songwriter and role credits",
        }
        overrides = [
            {**source, "composer": "George Gershwin", "composer_musicbrainz_id": "65744963-191a-44ef-a3c7-b693a808a158", "role": "composer"},
            {**source, "composer": "Ira Gershwin", "role": "lyricist"},
            {**source, "composer": "DuBose Heyward", "role": "lyricist"},
        ]
        import_manifest_composer_override(
            db, "recording-1", {"album": "Porgy and Bess"}, "Buzzard Song", overrides
        )
        credits = db.execute(
            "SELECT p.canonical_name,wc.role,wc.source_status FROM work_credit wc JOIN person p ON p.id=wc.person_id ORDER BY wc.role,p.canonical_name"
        ).fetchall()
        self.assertEqual(
            [tuple(row) for row in credits],
            [("George Gershwin", "composer", "verified"),
             ("DuBose Heyward", "lyricist", "verified"),
             ("Ira Gershwin", "lyricist", "verified")],
        )
        self.assertEqual(db.execute(
            "SELECT count(*) FROM source_assertion WHERE assertion_status='accepted' AND confidence='high'"
        ).fetchone()[0], 3)
        self.assertEqual(db.execute("SELECT count(*) FROM person").fetchone()[0], 3)
        self.assertEqual(
            {row[0] for row in db.execute("SELECT person_id FROM work_credit WHERE role='lyricist'")},
            {"existing-ira", "existing-dubose"},
        )

    def test_track_specific_session_personnel_imports_verified_credits_and_source(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,source_type TEXT,url TEXT,
                license_name TEXT,terms_url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE person(id TEXT PRIMARY KEY,canonical_name TEXT);
            CREATE TABLE recording_credit(id TEXT PRIMARY KEY,recording_id TEXT,person_id TEXT,
                credit_type TEXT,credited_as TEXT,role_note TEXT,source_status TEXT,display_order INTEGER);
            CREATE TABLE instrument(id TEXT PRIMARY KEY,name TEXT,family TEXT);
            CREATE TABLE recording_credit_instrument(credit_id TEXT,instrument_id TEXT,
                PRIMARY KEY(credit_id,instrument_id));
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,
                field_name TEXT,asserted_value TEXT,source_id TEXT REFERENCES source(id),source_url TEXT,
                source_locator TEXT,confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        album = {
            "album": "Sketches of Spain",
            "session_personnel_by_track": {
                "Concierto de Aranjuez: Adagio": {
                    "source_id": "miles-davis-official-track",
                    "source_name": "Miles Davis official track page",
                    "source_type": "discography",
                    "source_url": "https://milesdavis.com/track/concierto-de-aranjuez-adagio-mono-version/",
                    "attribution": "Official track-level session credits.",
                    "session_description": "Columbia 30th Street Studio, New York City, November 20, 1959",
                    "personnel": [
                        {"name": "Miles Davis", "instrument": "trumpet"},
                        {"name": "Jimmy Cobb", "instrument": "drums"},
                    ],
                }
            },
        }
        imported = import_manifest_session_personnel(
            db, "recording-1", album, "Concierto de Aranjuez: Adagio"
        )
        self.assertEqual(imported, 2)
        self.assertEqual(db.execute(
            "SELECT count(*) FROM recording_credit WHERE source_status='verified'"
        ).fetchone()[0], 2)
        self.assertEqual(db.execute(
            "SELECT source_type FROM source WHERE id='miles-davis-official-track'"
        ).fetchone()[0], "discography")
        self.assertEqual(db.execute(
            "SELECT count(*) FROM source_assertion WHERE assertion_status='accepted' AND confidence='high'"
        ).fetchone()[0], 2)

    def test_title_normalization_handles_accents_and_punctuation(self):
        self.assertEqual(norm("Blue Rondo à la Turk"), "blue rondo a la turk")
        self.assertEqual(norm("Syeeda's Song Flute"), "syeeda s song flute")

    def test_ensemble_credit_matches_article_and_ampersand_variants(self):
        credits = [{"name": "Art Blakey & The Jazz Messengers", "artist": {"name": "Art Blakey & The Jazz Messengers"}}]
        self.assertTrue(artist_credit_matches(credits, "Art Blakey and the Jazz Messengers"))

    def test_release_tracks_keep_disc_and_track_positions(self):
        release = {"media": [{"position": 1, "tracks": [
            {"position": 1, "title": "So What", "recording": {"id": "rec-1", "title": "So What"}},
            {"position": 2, "title": "Freddie Freeloader", "recording": {"id": "rec-2", "title": "Freddie Freeloader"}},
        ]}]}
        rows = release_tracks(release)
        self.assertEqual([(r["title"], r["disc"], r["number"]) for r in rows],
                         [("So What", 1, 1), ("Freddie Freeloader", 1, 2)])

    def test_release_track_duration_preferred_when_recording_length_missing(self):
        row = {"track": {"length": 572000}, "recording": {"id": "rec-1"}}
        self.assertEqual(release_track_duration_ms(row), 572000)

    def test_release_track_duration_falls_back_to_recording_length(self):
        row = {"track": {"length": None}, "recording": {"length": 571000}}
        self.assertEqual(release_track_duration_ms(row), 571000)

    def test_release_track_duration_ignores_invalid_or_nonpositive_lengths(self):
        row = {"track": {"length": 0}, "recording": {"length": "invalid"}}
        self.assertIsNone(release_track_duration_ms(row))

    def test_known_live_soundtrack_title_is_classified_as_live(self):
        # This specific soundtrack is the 1958 Newport Jazz Festival live film.
        self.assertTrue(live_release_title("Jazz on a Summer's Day"))
        self.assertTrue(live_release_title("Live at Newport 1958"))


    def test_time_out_uses_original_stereo_lp_not_reel_to_reel_reference(self):
        from pathlib import Path
        import json
        manifest=json.loads((Path(__file__).resolve().parents[1]/"data/pilot-albums.json").read_text(encoding="utf-8"))
        album=next(item for item in manifest["albums"] if item["album"]=="Time Out")
        self.assertEqual(album["musicbrainz_release_id"],"fdc00f1e-7d3b-4f5b-bf87-7da137060921")
        self.assertIn("CS 8192",album["musicbrainz_release_note"])
        self.assertTrue(album["musicbrainz_release_is_original"])

    def test_original_release_metadata_score_requires_exact_catalog_and_format(self):
        original = {
            "release_year": 1959, "release_date": "1959-08-17",
            "country": "US", "label": "Columbia",
            "catalog_number": "CS 8163", "format": "Vinyl",
        }
        correct = {
            "date": "1959-08-17", "country": "US",
            "label-info": [{"catalog-number": "CS 8163", "label": {"name": "Columbia"}}],
            "media": [{"format": '12" Vinyl'}],
        }
        score, matches = original_release_metadata_score(correct, original)
        self.assertIn("catalog number", matches)
        self.assertIn("format", matches)
        wrong = {**correct, "label-info": [{"catalog-number": "CT 8163", "label": {"name": "Columbia"}}]}
        _, wrong_matches = original_release_metadata_score(wrong, original)
        self.assertNotIn("catalog number", wrong_matches)


    def test_moanin_musicbrainz_original_title_alias_is_accepted(self):
        album = {
            "album": "Moanin'",
            "musicbrainz_title_aliases": ["Art Blakey and The Jazz Messengers"],
        }
        release = {"title": "Art Blakey and The Jazz Messengers"}
        self.assertTrue(release_title_matches(release, album))
        self.assertFalse(release_title_matches({"title": "Jazz on a Summer's Day"}, album))

    def test_kind_of_blue_uses_five_track_original_stereo_lp_release(self):
        import json
        from pathlib import Path
        manifest = json.loads((Path(__file__).resolve().parents[1] / "data" / "pilot-albums.json").read_text())
        album = next(a for a in manifest["albums"] if a["album"] == "Kind of Blue")
        self.assertEqual(album["musicbrainz_release_id"], "bee5e0cd-1767-4a8e-9578-6455e87ba60b")
        self.assertIn("five", album["musicbrainz_release_note"].casefold())
        self.assertEqual(len(album["tracks"]), 5)

    def test_moanin_uses_original_six_track_blp4003_musicbrainz_release(self):
        import json
        from pathlib import Path
        manifest = json.loads((Path(__file__).resolve().parents[1] / "data" / "pilot-albums.json").read_text())
        album = next(a for a in manifest["albums"] if a["album"] == "Moanin'")
        self.assertEqual(album["musicbrainz_release_id"], "68cf83c9-3f68-4af2-9edd-37f22d5da600")
        self.assertTrue(album.get("musicbrainz_release_is_original", False))
        self.assertEqual(album["original_release"]["catalog_number"], "BLP 4003")
        self.assertEqual(album["original_release"]["source_id"], "blue-note-catalog-pdf")
        self.assertEqual(album["original_release"]["release_date"], "1959-01")
        self.assertEqual(album["release_year"], 1958)
        self.assertIn("Art Blakey and The Jazz Messengers", album["musicbrainz_title_aliases"])
        self.assertEqual(len(album["tracks"]), 6)

    def test_musicbrainz_lookup_encodes_include_list_as_separated_parameters(self):
        class Response:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {"id": "rec-1"}
        class Session:
            def get(self, url, params, timeout):
                self.params = params
                return Response()
        class Client:
            max_retries = 0
            pause = 0
            last_request = 0
            session = Session()
            def _retry_after(self, response): return None
        client = Client()
        lookup_entity(client, "recording", "rec-1",
                      "artist-credits+work-rels+work-level-rels+artist-rels")
        self.assertEqual(client.session.params["inc"],
                         "artist-credits work-rels work-level-rels artist-rels")

    def test_optional_recording_relationship_lookup_falls_back_after_transient_503(self):
        from unittest.mock import patch
        class Response:
            status_code = 503
            def raise_for_status(self):
                import requests
                raise requests.HTTPError("503 unavailable")
        class Session:
            calls = 0
            def get(self, *args, **kwargs):
                self.calls += 1
                return Response()
        class Client:
            max_retries = 5
            pause = 0
            last_request = 0
            session = Session()
            def _retry_after(self, response): return None
        client = Client()
        with patch("scripts.build_pilot_catalog.time.sleep"):
            result = lookup_entity(client, "recording", "rec-1",
                                   "artist-credits+work-rels", optional=True)
        self.assertEqual(result, {"id": "rec-1"})
        self.assertEqual(client.session.calls, 2)

    def test_required_release_lookup_retries_transient_503(self):
        from unittest.mock import patch
        import requests
        class Response:
            def __init__(self, status):
                self.status_code = status
            def raise_for_status(self):
                if self.status_code >= 400:
                    raise requests.HTTPError(f"{self.status_code} unavailable")
            def json(self):
                return {"id": "release-1"}
        class Session:
            calls = 0
            def get(self, *args, **kwargs):
                self.calls += 1
                return Response(503 if self.calls < 3 else 200)
        class Client:
            max_retries = 8
            pause = 0
            last_request = 0
            session = Session()
            def _retry_after(self, response): return None
        client = Client()
        with patch("scripts.build_pilot_catalog.time.sleep"):
            result = lookup_entity(client, "release", "release-1", "recordings+media")
        self.assertEqual(result, {"id": "release-1"})
        self.assertEqual(client.session.calls, 3)

    def test_ensure_recording_verifies_only_an_established_musicbrainz_identity(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE recording (
                id TEXT PRIMARY KEY,
                canonical_title TEXT NOT NULL,
                duration_ms INTEGER,
                review_status TEXT NOT NULL
            );
            CREATE TABLE external_identifier (
                id TEXT PRIMARY KEY,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                external_id TEXT NOT NULL,
                source_id TEXT
            );
        """)
        recording = {"id": "recording-mbid", "title": "Woody’n You", "length": 220000}
        recording_id = ensure_recording(db, recording)
        row = db.execute(
            "SELECT review_status,duration_ms FROM recording WHERE id=?",
            (recording_id,),
        ).fetchone()
        self.assertEqual(row, ("verified", 220000))
        db.execute(
            "UPDATE recording SET review_status='candidate' WHERE id=?",
            (recording_id,),
        )
        ensure_recording(db, recording)
        status = db.execute(
            "SELECT review_status FROM recording WHERE id=?",
            (recording_id,),
        ).fetchone()[0]
        self.assertEqual(status, "verified")
        db.close()

    def test_recording_fallback_requires_exact_title_artist_and_year(self):
        payload = {"recordings": [
            {"id": "wrong-year", "title": "Freddie Freeloader", "first-release-date": "1960",
             "artist-credit": [{"name": "Miles Davis", "artist": {"name": "Miles Davis"}}]},
            {"id": "correct", "title": "Freddie Freeloader", "first-release-date": "1959",
             "artist-credit": [{"name": "Miles Davis", "artist": {"name": "Miles Davis"}}]},
            {"id": "wrong-artist", "title": "Freddie Freeloader", "first-release-date": "1959",
             "artist-credit": [{"name": "Other Artist", "artist": {"name": "Other Artist"}}]},
        ]}
        client = FakeClient(payload)
        album = {"album": "Kind of Blue", "artist": "Miles Davis", "release_year": 1959}
        result = find_recording(client, album, "Freddie Freeloader")
        self.assertEqual(result["id"], "correct")
        self.assertEqual(client.query[0], "recording")

    def test_recording_fallback_uses_explicit_title_alias_and_exact_release(self):
        candidate = {"id": "04f56c42-ea9e-4d9a-8205-b7b624133219",
                     "title": "Mr. Walker (Renie)", "first-release-date": "1960",
                     "artist-credit": [{"name": "Wes Montgomery", "artist": {"name": "Wes Montgomery"}}]}
        client = FakeClient({"recordings": [candidate]})
        album = {
            "album": "The Incredible Jazz Guitar of Wes Montgomery",
            "artist": "Wes Montgomery",
            "release_year": 1960,
            "track_title_aliases": {"Mister Walker": ["Mr. Walker", "Mr. Walker (Renie)"]},
        }
        with patch("scripts.build_pilot_catalog.lookup_entity", return_value={
            "id": candidate["id"],
            "releases": [{"id": "pinned-release", "title": album["album"]}],
            "relations": [{"type": "composer", "artist": {"name": "Wes Montgomery"}}],
        }) as lookup:
            result = find_recording(client, album, "Mister Walker", "pinned-release")
        self.assertEqual(result["id"], candidate["id"])
        self.assertEqual(result["relations"][0]["artist"]["name"], "Wes Montgomery")
        includes = lookup.call_args.args[3]
        self.assertIn("work-rels", includes)
        self.assertIn("work-level-rels", includes)
        self.assertNotIn("recording-level-rels", includes)
        self.assertNotIn("artists+", includes)

    def test_recording_fallback_requires_membership_in_the_exact_pinned_release(self):
        candidate = {"id": "recording-mbid", "title": "Poinciana", "first-release-date": "1958",
                     "artist-credit": [{"name": "Ahmad Jamal Trio", "artist": {"name": "Ahmad Jamal Trio"}}]}
        client = FakeClient({"recordings": [candidate]})
        album = {"album": "Ahmad Jamal at the Pershing: But Not for Me",
                 "artist": "Ahmad Jamal Trio", "release_year": 1958}
        with patch("scripts.build_pilot_catalog.lookup_entity", return_value={
            "id": "recording-mbid",
            "releases": [{"id": "pinned-release", "title": album["album"]}],
        }):
            result = find_recording(client, album, "Poinciana", "pinned-release")
        self.assertEqual(result["id"], "recording-mbid")

    def test_recording_fallback_rejects_candidates_not_on_the_pinned_release(self):
        candidate = {"id": "recording-mbid", "title": "Poinciana", "first-release-date": "1958",
                     "artist-credit": [{"name": "Ahmad Jamal Trio", "artist": {"name": "Ahmad Jamal Trio"}}]}
        client = FakeClient({"recordings": [candidate]})
        album = {"album": "Ahmad Jamal at the Pershing: But Not for Me",
                 "artist": "Ahmad Jamal Trio", "release_year": 1958}
        with patch("scripts.build_pilot_catalog.lookup_entity", return_value={
            "id": "recording-mbid",
            "releases": [{"id": "different-release", "title": "Other live album"}],
        }):
            with self.assertRaisesRegex(RuntimeError, "linked to selected original release"):
                find_recording(client, album, "Poinciana", "pinned-release")

    def test_recording_fallback_refuses_ambiguous_matches(self):
        candidate = {"title": "Naima", "first-release-date": "1960",
                     "artist-credit": [{"name": "John Coltrane", "artist": {"name": "John Coltrane"}}]}
        client = FakeClient({"recordings": [{**candidate, "id": "one"}, {**candidate, "id": "two"}]})
        album = {"album": "Giant Steps", "artist": "John Coltrane", "release_year": 1960}
        with self.assertRaisesRegex(RuntimeError, "Ambiguous"):
            find_recording(client, album, "Naima")


if __name__ == "__main__":
    unittest.main()
