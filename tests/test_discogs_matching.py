import sqlite3
import unittest

from scripts.ingest_discogs import (
    credit_applies_to_position, import_releases, instrument_names,
    match_recording, normalize_name,
)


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

    def test_match_requires_exact_title_duration_and_artist(self):
        index = {
            "so what": [{
                "id": "r1", "duration_ms": 562000,
                "artist_names": {"miles davis"},
            }]
        }
        track = {
            "title": "So What", "duration_ms": 564000,
            "artists": [{"name": "Miles Davis"}],
        }
        self.assertEqual(match_recording(track, [], index), "r1")
        track["duration_ms"] = 566000
        self.assertIsNone(match_recording(track, [], index))
        track["duration_ms"] = 562000
        track["artists"] = [{"name": "John Coltrane"}]
        self.assertIsNone(match_recording(track, [], index))

    def test_ambiguous_recording_matches_are_skipped(self):
        index = {"so what": [
            {"id": "r1", "duration_ms": 562000, "artist_names": {"miles davis"}},
            {"id": "r2", "duration_ms": 563000, "artist_names": {"miles davis"}},
        ]}
        track = {"title": "So What", "duration_ms": 562000, "artists": [{"name": "Miles Davis"}]}
        self.assertIsNone(match_recording(track, [], index))

    def test_import_adds_only_track_level_performer_credits(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE source(id TEXT PRIMARY KEY,name TEXT,source_type TEXT,url TEXT,license_name TEXT,terms_url TEXT,attribution_text TEXT,notes TEXT);
            CREATE TABLE person(id TEXT PRIMARY KEY,canonical_name TEXT NOT NULL,sort_name TEXT,birth_date TEXT,birth_precision TEXT DEFAULT 'unknown',death_date TEXT,death_precision TEXT DEFAULT 'unknown',biography TEXT,wikidata_id TEXT,musicbrainz_id TEXT);
            CREATE TABLE person_alias(person_id TEXT,alias TEXT,source_id TEXT,PRIMARY KEY(person_id,alias));
            CREATE TABLE instrument(id TEXT PRIMARY KEY,name TEXT UNIQUE,family TEXT);
            CREATE TABLE recording(id TEXT PRIMARY KEY,canonical_title TEXT,duration_ms INTEGER);
            CREATE TABLE recording_artist_credit(recording_id TEXT,credited_name TEXT);
            CREATE TABLE recording_credit(id TEXT PRIMARY KEY,recording_id TEXT,person_id TEXT,credit_type TEXT,credited_as TEXT,role_note TEXT,source_status TEXT,UNIQUE(recording_id,person_id,credit_type,credited_as));
            CREATE TABLE recording_credit_instrument(credit_id TEXT,instrument_id TEXT,PRIMARY KEY(credit_id,instrument_id));
            CREATE TABLE external_identifier(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,namespace TEXT,external_id TEXT,source_id TEXT,UNIQUE(namespace,external_id));
            CREATE TABLE source_assertion(id TEXT PRIMARY KEY,entity_type TEXT,entity_id TEXT,field_name TEXT,asserted_value TEXT,source_id TEXT,source_url TEXT,confidence TEXT,assertion_status TEXT,notes TEXT);
        """)
        db.execute("INSERT INTO recording VALUES('r1','So What',562000)")
        db.execute("INSERT INTO recording_artist_credit VALUES('r1','Miles Davis')")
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


if __name__ == "__main__":
    unittest.main()
