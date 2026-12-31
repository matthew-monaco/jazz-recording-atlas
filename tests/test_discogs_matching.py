"""Tests conservative matching of Discogs track credits to existing MusicBrainz recording identities."""

import json
import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_discogs import (
    credit_applies_to_position, ensure_recording_search_index, import_releases, instrument_names,
    iter_staged_discogs_releases, normalize_name, resolve_person,
)
from scripts.recording_matcher import match_recording, match_recording_sqlite


class DiscogsMatchingTests(unittest.TestCase):
    def test_normalizes_names_and_discogs_disambiguation(self):
        self.assertEqual(normalize_name("Cannonball Adderley (2)"), "cannonball adderley")
        self.assertEqual(normalize_name("Naná Vasconcelos"), "nana vasconcelos")

    def test_instrument_role_mapping_ignores_non_performance_roles(self):
        self.assertEqual(instrument_names("Tenor Saxophone"), ["Tenor Saxophone"])
        self.assertEqual(instrument_names("Piano, Vocals"), ["Piano", "Vocals"])
        self.assertEqual(instrument_names("Written-By, Producer"), [])

    def test_release_credit_track_ranges(self):
        credit = {"tracks": "A1 to A3"}
        positions = ["A1", "A2", "A3", "B1"]
        self.assertTrue(credit_applies_to_position(credit, "A2", positions))
        self.assertFalse(credit_applies_to_position(credit, "B1", positions))
        self.assertFalse(credit_applies_to_position({"tracks": ""}, "A1", positions))

    def test_fuzzy_title_match_uses_artist_and_soft_duration(self):
        index = {
            "so": [{"id":"r1","title":"So What","duration_ms":562000,"artist_names":{"miles davis"}}],
            "what": [{"id":"r1","title":"So What","duration_ms":562000,"artist_names":{"miles davis"}}],
        }
        track = {"title":"So-Whatt","duration_ms":570000,"artists":[{"name":"Miles Davis"}]}
        self.assertEqual(match_recording(track, [], index), "r1")
        track["duration_ms"] = None
        self.assertEqual(match_recording(track, [], index), "r1")
        track["artists"] = [{"name":"Miles Davis (2)"}]
        self.assertEqual(match_recording(track, [], index), "r1")
        track["artists"] = [{"name":"John Coltrane"}]
        self.assertIsNone(match_recording(track, [], index))

    def test_sqlite_fts_matcher_finds_fuzzy_titles_without_catalog_ram_index(self):
        db = sqlite3.connect(":memory:")
        db.executescript((Path(__file__).resolve().parents[1] / "data" / "schema.sql").read_text(encoding="utf-8"))
        db.execute("INSERT INTO person(id,canonical_name) VALUES('p1','Miles Davis')")
        db.execute("INSERT INTO recording(id,canonical_title,duration_ms) VALUES('r1','So What',562000)")
        db.execute("""INSERT INTO recording_artist_credit
          (id,recording_id,artist_mbid,credited_name,artist_type,person_id)
          VALUES('c1','r1','mb-artist-1','Miles Davis','person','p1')""")
        ensure_recording_search_index(db)
        track = {"title":"So-Whatt","duration_ms":570000,"artists":[{"name":"Miles Davis"}]}
        self.assertEqual(match_recording_sqlite(db,track,[]),"r1")
        take_track = {"title":"So What (Take 2)","duration_ms":562000,"artists":[{"name":"Miles Davis"}]}
        self.assertIsNone(match_recording_sqlite(db,take_track,[]))
        db.close()

    def test_explicit_alternate_takes_never_match_each_other(self):
        candidate = {"id":"take1","title":"All Blues (Take 1)","duration_ms":600000,"artist_names":{"miles davis"}}
        index = {"all":[candidate],"blues":[candidate]}
        track = {"title":"All Blues (Take 2)","duration_ms":600000,"artists":[{"name":"Miles Davis"}]}
        self.assertIsNone(match_recording(track, [], index))

    def test_take_marker_omission_is_not_automatic_merge(self):
        candidate = {"id":"take1","title":"All Blues (Take 1)","duration_ms":600000,"artist_names":{"miles davis"}}
        index = {"all":[candidate],"blues":[candidate]}
        track = {"title":"All Blues","duration_ms":600000,"artists":[{"name":"Miles Davis"}]}
        self.assertIsNone(match_recording(track, [], index))

    def test_ambiguous_recording_matches_are_skipped(self):
        index = {"so what": [
            {"id": "r1", "title": "So What", "duration_ms": 562000, "artist_names": {"miles davis"}},
            {"id": "r2", "title": "So What", "duration_ms": 563000, "artist_names": {"miles davis"}},
        ]}
        track = {"title": "So What", "duration_ms": 562000, "artists": [{"name": "Miles Davis"}]}
        self.assertIsNone(match_recording(track, [], index))

    def test_import_is_idempotent_and_reuses_preexisting_instrument(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO recording(id,canonical_title,duration_ms) VALUES('r1','So What',562000)")
        db.execute("INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('p1','Miles Davis','mbid-miles')")
        db.execute(
            """INSERT INTO recording_artist_credit
            (id,recording_id,artist_mbid,credited_name,artist_type,person_id)
            VALUES('rac1','r1','mbid-miles','Miles Davis','person','p1')"""
        )
        db.execute("INSERT INTO instrument(id,name) VALUES('existing-piano','Piano')")
        release = {
            "discogs_release_id": "101", "source_url": "https://www.discogs.com/release/101",
            "artists": [{"name": "Miles Davis", "discogs_artist_id": "1"}],
            "tracks": [{
                "position": "A1", "title": "So What", "duration_ms": 562000,
                "artists": [{"name": "Miles Davis"}],
                "credits": [{"name": "Wynton Kelly", "discogs_artist_id": "4", "role": "Piano"}],
            }],
        }
        import_releases(db, iter([release]))
        import_releases(db, iter([release]))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_credit").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM source_assertion").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_credit_instrument").fetchone()[0], 1)
        self.assertEqual(
            db.execute("SELECT instrument_id FROM recording_credit_instrument").fetchone()[0],
            "existing-piano",
        )



    def test_import_persists_release_metadata_labels_identifiers_and_track_credits(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO recording(id,canonical_title,duration_ms) VALUES('r1','So What',562000)")
        db.execute("INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('p1','Miles Davis','mbid-miles')")
        db.execute(
            """INSERT INTO recording_artist_credit
            (id,recording_id,artist_mbid,credited_name,artist_type,person_id)
            VALUES('rac1','r1','mbid-miles','Miles Davis','person','p1')"""
        )
        release = {
            "discogs_release_id": "901", "discogs_master_id": "77",
            "title": "Kind of Blue", "released": "1959-08-17", "year": "1959",
            "country": "US", "source_url": "https://www.discogs.com/release/901",
            "labels": [
                {"discogs_label_id": "5", "name": "Columbia", "catalog_number": "CL 1355"},
                {"discogs_label_id": "6", "name": "Columbia", "catalog_number": "CS 8163"},
            ],
            "identifiers": [
                {"type": "Barcode", "value": "0123456789"},
                {"type": "Matrix / Runout", "value": "XSM-47884-1A"},
            ],
            "formats": [{"name": "Vinyl", "quantity": "2", "descriptions": ["LP", "Album"]}],
            "genres": ["Jazz"], "styles": ["Modal"],
            "artists": [{"name": "Miles Davis", "discogs_artist_id": "1"}],
            "tracks": [{
                "order": 1, "position": "A1", "title": "So What", "duration_ms": 562000,
                "artists": [{"name": "Miles Davis"}],
                "credits": [{"name": "Cannonball Adderley", "discogs_artist_id": "3", "role": "Alto Saxophone"}],
            }],
        }
        scanned, matched, added = import_releases(db, iter([release]))
        self.assertEqual((scanned, matched, added), (1, 1, 1))
        row = db.execute(
            "SELECT title,release_date,release_date_precision,country,label,catalog_number,format,discogs_release_id FROM release"
        ).fetchone()
        self.assertEqual(row, ("Kind of Blue", "1959-08-17", "day", "US", "Columbia", "CL 1355", "2 x Vinyl, LP, Album", "901"))
        self.assertEqual(
            db.execute(
                """SELECT source_artist_id,credited_name,display_order
                   FROM release_source_artist_credit"""
            ).fetchall(),
            [("1", "Miles Davis", 1)],
        )
        track = db.execute(
            "SELECT recording_id,position,track_title,duration_ms FROM release_track"
        ).fetchone()
        self.assertEqual(track, ("r1", "A1", "So What", 562000))
        self.assertEqual(
            db.execute(
                "SELECT discogs_artist_id,credited_name,display_order FROM release_track_artist_credit"
            ).fetchall(),
            [(None, "Miles Davis", 1)],
        )
        self.assertEqual(
            db.execute("SELECT tag,tag_type FROM release_tag ORDER BY tag_type").fetchall(),
            [("Jazz", "genre"), ("Modal", "style")],
        )
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release_label").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release_identifier").fetchone()[0], 2)
        self.assertGreaterEqual(
            db.execute("SELECT COUNT(*) FROM source_assertion WHERE entity_type='release'").fetchone()[0],
            6,
        )
        import_releases(db, iter([release]))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release_track").fetchone()[0], 1)



    def test_discogs_release_fills_missing_fields_on_unique_musicbrainz_release_match(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO recording(id,canonical_title,duration_ms) VALUES('r1','So What',562000)")
        db.execute("INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('p1','Miles Davis','mbid-miles')")
        db.execute(
            """INSERT INTO recording_artist_credit
            (id,recording_id,artist_mbid,credited_name,artist_type,person_id)
            VALUES('rac1','r1','mbid-miles','Miles Davis','person','p1')"""
        )
        db.execute(
            """INSERT INTO release
               (id,title,release_date,release_date_precision,country,label,catalog_number,musicbrainz_release_id)
               VALUES('mb-release','Kind of Blue','1959','year','US','Columbia','CL 1355','mbid-release')"""
        )
        db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,disc_number,track_number,track_title,duration_ms)
               VALUES('mb-track','mb-release','r1',1,1,'So What',562000)"""
        )
        release = {
            "discogs_release_id": "902", "title": "Kind of Blue",
            "released": "1959-08-17", "year": "1959", "country": "US",
            "source_url": "https://www.discogs.com/release/902",
            "labels": [{"name": "Columbia", "catalog_number": "CL 1355"}],
            "formats": [{"name": "Vinyl", "descriptions": ["LP", "Album"]}],
            "genres": ["Jazz"], "styles": ["Modal"],
            "artists": [{"name": "Miles Davis"}],
            "tracks": [{
                "order": 1, "position": "A1", "title": "So What", "duration_ms": 562000,
                "artists": [{"name": "Miles Davis"}], "credits": [],
            }],
        }
        import_releases(db, iter([release]))
        row = db.execute(
            "SELECT id,release_date,release_date_precision,format,discogs_release_id FROM release"
        ).fetchone()
        self.assertEqual(row, ("mb-release", "1959", "year", "Vinyl, LP, Album", "902"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release_track").fetchone()[0], 1)
        self.assertEqual(
            db.execute("SELECT recording_id,position FROM release_track WHERE id='mb-track'").fetchone(),
            ("r1", "A1"),
        )
        self.assertEqual(
            db.execute(
                "SELECT COUNT(*) FROM source_assertion WHERE entity_type='release' AND field_name='release_date' AND asserted_value='1959-08-17'"
            ).fetchone()[0],
            1,
        )



    def test_import_persists_release_metadata_and_links_matched_tracks(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO recording(id,canonical_title,duration_ms) VALUES('r1','So What',562000)")
        db.execute("INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('p1','Miles Davis','mbid-miles')")
        db.execute(
            """INSERT INTO recording_artist_credit
            (id,recording_id,artist_mbid,credited_name,artist_type,person_id)
            VALUES('rac1','r1','mbid-miles','Miles Davis','person','p1')"""
        )
        release = {
            "discogs_release_id": "901", "discogs_master_id": "77",
            "title": "Kind of Blue", "released": "1959-08-17", "year": "1959",
            "country": "US", "source_url": "https://www.discogs.com/release/901",
            "labels": [{"name": "Columbia", "catalog_number": "CL 1355"}],
            "formats": [{"name": "Vinyl", "descriptions": ["LP", "Album"]}],
            "genres": ["Jazz"], "styles": ["Modal"],
            "artists": [{"name": "Miles Davis", "discogs_artist_id": "1"}],
            "tracks": [{
                "order": 1, "position": "A1", "title": "So What", "duration_ms": 562000,
                "artists": [{"name": "Miles Davis"}],
                "credits": [{"name": "Cannonball Adderley", "discogs_artist_id": "3", "role": "Alto Saxophone"}],
            }],
        }
        scanned, matched, added = import_releases(db, iter([release]))
        self.assertEqual((scanned, matched, added), (1, 1, 1))
        row = db.execute(
            "SELECT title,release_date,release_date_precision,country,label,catalog_number,format,discogs_release_id FROM release"
        ).fetchone()
        self.assertEqual(row, ("Kind of Blue", "1959-08-17", "day", "US", "Columbia", "CL 1355", "Vinyl, LP, Album", "901"))
        track = db.execute(
            "SELECT recording_id,position,track_title,duration_ms FROM release_track"
        ).fetchone()
        self.assertEqual(track, ("r1", "A1", "So What", 562000))
        self.assertEqual(
            db.execute("SELECT tag,tag_type FROM release_tag ORDER BY tag_type").fetchall(),
            [("Jazz", "genre"), ("Modal", "style")],
        )
        self.assertEqual(db.execute("SELECT earliest_release_date FROM recording WHERE id='r1'").fetchone()[0], None)
        self.assertEqual(
            db.execute("SELECT field_name FROM source_assertion WHERE field_name='release_appearance_date'").fetchone()[0],
            "release_appearance_date",
        )
        import_releases(db, iter([release]))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM release_track").fetchone()[0], 1)

    def test_resolve_person_prefers_existing_discogs_identity_mapping(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO source(id,name,source_type) VALUES('discogs-data-dump','Discogs','database')")
        db.execute("INSERT INTO person(id,canonical_name) VALUES('p1','Thelonious Monk')")
        db.execute(
            """INSERT INTO external_identifier
            (id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES('x1','person','p1','discogs-artist','123','discogs-data-dump')"""
        )
        resolved = resolve_person(db, {"name": "Monk, Thelonious", "discogs_artist_id": "123"}, {})
        self.assertEqual(resolved, "p1")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM person").fetchone()[0], 1)

    def test_distinct_discogs_artist_ids_are_not_merged_by_name(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO source(id,name,source_type) VALUES('discogs-data-dump','Discogs','database')")
        db.execute("INSERT INTO person(id,canonical_name) VALUES('existing','John Smith')")
        person_index = {"john smith": {"existing"}}
        resolved = resolve_person(
            db, {"name": "John Smith", "discogs_artist_id": "artist-456"}, person_index
        )
        self.assertNotEqual(resolved, "existing")
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM person WHERE canonical_name='John Smith'").fetchone()[0],
            2,
        )
        self.assertEqual(
            db.execute(
                "SELECT entity_id FROM external_identifier WHERE namespace='discogs-artist' AND external_id='artist-456'"
            ).fetchone()[0],
            resolved,
        )

    def test_import_adds_only_track_level_performer_credits(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute("INSERT INTO recording(id,canonical_title,duration_ms) VALUES('r1','So What',562000)")
        db.execute("INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('p1','Miles Davis','mbid-miles')")
        db.execute(
            """INSERT INTO recording_artist_credit
            (id,recording_id,artist_mbid,credited_name,artist_type,person_id)
            VALUES('rac1','r1','mbid-miles','Miles Davis','person','p1')"""
        )
        release = {
            "discogs_release_id": "100", "source_url": "https://www.discogs.com/release/100",
            "artists": [{"name": "Miles Davis", "discogs_artist_id": "1"}],
            "credits": [{"name": "John Coltrane", "discogs_artist_id": "2", "role": "Tenor Saxophone", "tracks": ""}],
            "tracks": [{
                "position": "A1", "title": "So What", "duration_ms": 562000,
                "artists": [{"name": "Miles Davis"}],
                "credits": [{"name": "Cannonball Adderley", "discogs_artist_id": "3", "role": "Alto Saxophone"}],
            }],
        }
        scanned, matched, added = import_releases(db, iter([release]))
        self.assertEqual((scanned, matched, added), (1, 1, 1))
        row = db.execute("SELECT credited_as,role_note FROM recording_credit").fetchone()
        self.assertEqual(row, ("Cannonball Adderley", "Alto Saxophone"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM source_assertion").fetchone()[0], 1)
        locator = db.execute("SELECT source_locator FROM source_assertion").fetchone()[0]
        self.assertEqual(locator, "Release 100; track A1")
        assertion = __import__("json").loads(db.execute("SELECT asserted_value FROM source_assertion").fetchone()[0])
        self.assertEqual(assertion["person_id"], db.execute(
            "SELECT person_id FROM recording_credit WHERE credited_as='Cannonball Adderley'"
        ).fetchone()[0])


    def test_migrates_legacy_unique_master_identifier_to_many_to_many_table(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute(
            "INSERT INTO source(id,name,source_type) VALUES('discogs-data-dump','Discogs dump','database')"
        )
        db.execute("INSERT INTO release(id,title) VALUES('r1','Kind of Blue')")
        db.execute(
            """INSERT INTO external_identifier
               (id,entity_type,entity_id,namespace,external_id,source_id)
               VALUES('old-master-id','release','r1','discogs-master','77','discogs-data-dump')"""
        )
        import_releases(db, iter([]))
        row = db.execute(
            """SELECT release_id,external_id FROM release_source_identifier
               WHERE namespace='discogs-master'"""
        ).fetchone()
        self.assertEqual(row, ("r1", "77"))


    def test_shared_discogs_master_id_is_retained_for_each_release_edition(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        releases = [
            {
                "discogs_release_id": "1001", "discogs_master_id": "77",
                "title": "Kind of Blue", "year": "1959",
                "artists": [{"name": "Miles Davis", "discogs_artist_id": "1"}],
                "tracks": [],
            },
            {
                "discogs_release_id": "1002", "discogs_master_id": "77",
                "title": "Kind of Blue", "year": "1960",
                "artists": [{"name": "Miles Davis", "discogs_artist_id": "1"}],
                "tracks": [],
            },
        ]
        scanned, matched, added = import_releases(db, iter(releases))
        self.assertEqual((scanned, matched, added), (2, 0, 0))
        rows = db.execute(
            """SELECT r.discogs_release_id, x.external_id, x.source_locator
               FROM release_source_identifier x JOIN release r ON r.id=x.release_id
               WHERE x.namespace='discogs-master' ORDER BY r.discogs_release_id"""
        ).fetchall()
        self.assertEqual(
            [(row[0], row[1]) for row in rows],
            [("1001", "77"), ("1002", "77")],
        )
        self.assertIn("release 1001", rows[0][2])
        self.assertIn("release 1002", rows[1][2])


class DiscogsStagedJsonlTests(unittest.TestCase):
    def test_reads_valid_staged_release_records(self):
        import io
        record = {
            "discogs_release_id": "123",
            "title": "A Jazz Album",
            "tracks": [{"title": "A Tune"}],
        }
        stream = io.BytesIO((json.dumps(record) + "\n").encode("utf-8"))
        self.assertEqual(list(iter_staged_discogs_releases(stream)), [record])

    def test_rejects_invalid_or_incomplete_jsonl_rows(self):
        import io
        with self.assertRaisesRegex(ValueError, "invalid staged Discogs JSONL"):
            list(iter_staged_discogs_releases(io.BytesIO(b"{bad json}\n")))
        with self.assertRaisesRegex(ValueError, "must be an object"):
            list(iter_staged_discogs_releases(io.BytesIO(b"[]\n")))
        with self.assertRaisesRegex(ValueError, "lacks a release ID"):
            list(iter_staged_discogs_releases(io.BytesIO(b'{"tracks":[]}\n')))


if __name__ == "__main__":
    unittest.main()
