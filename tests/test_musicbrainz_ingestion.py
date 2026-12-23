"""Tests MusicBrainz starter-catalog search, parsing, provenance, and conservative candidate creation."""

import sqlite3
import unittest
from unittest.mock import Mock, patch

import requests

from scripts.ingest_musicbrainz import (
    MusicBrainzClient, SOURCE_ID, RECORDING_BROWSE_INCLUDES, artist_credit_entries, normalize_artist_type, import_recording_artist_credits, choose_exact_artist,
    register_source, stable_id, work_relationship_entries, import_work_relationships,
    import_artist_work_relationships, import_recording_identifiers,
    spotify_track_ids_from_recording, import_recording_spotify_links,
    select_artist_batch,
    recording_personnel_relationship_entries, import_recording_personnel_relationships,
    recording_session_relationship_entries, import_recording_session_relationships,
)


class MusicBrainzIngestionTests(unittest.TestCase):
    def test_seed_artist_batches_are_stable_and_non_overlapping(self):
        names = ["A", "B", "C", "D", "E"]
        first = select_artist_batch(names, 0, 2)
        second = select_artist_batch(names, 2, 2)
        final = select_artist_batch(names, 4, 2)
        self.assertEqual(first, ["A", "B"])
        self.assertEqual(second, ["C", "D"])
        self.assertEqual(final, ["E"])
        self.assertEqual(select_artist_batch(names, 2), ["C", "D", "E"])
        with self.assertRaises(ValueError):
            select_artist_batch(names, -1, 2)

    def test_recording_browse_requests_work_level_relationships_in_one_pass(self):
        includes = set(RECORDING_BROWSE_INCLUDES.split("+"))
        self.assertTrue({"work-rels", "work-level-rels", "artist-rels", "url-rels", "isrcs", "artist-credits"}.issubset(includes))

    def test_artist_credit_extracts_artist_and_ignores_join_phrase(self):
        credit = [
            {"artist": {"id": "abc", "name": "Miles Davis"}, "name": "Miles Davis"},
            {"joinphrase": " & "},
            {"artist": {"id": "def", "name": "Gil Evans"}, "name": "Gil Evans"},
        ]
        self.assertEqual(
            artist_credit_entries(credit),
            [{"id": "abc", "name": "Miles Davis", "entityType": "unknown"}, {"id": "def", "name": "Gil Evans", "entityType": "unknown"}],
        )

    def test_artist_credit_handles_missing_data(self):
        self.assertEqual(artist_credit_entries(None), [])
        self.assertEqual(artist_credit_entries([{"name": "Unknown"}]), [])


    def test_artist_credit_distinguishes_people_groups_and_unknowns(self):
        credits = [
            {"artist": {"id": "person-id", "name": "Bill Evans", "type": "Person"}},
            {"artist": {"id": "group-id", "name": "Bill Evans Trio", "type": "Group"}},
            {"artist": {"id": "unknown-id", "name": "Unresolved Act"}},
            {"artist": {"id": "seed-id", "name": "Thelonious Monk"}},
        ]
        entries = artist_credit_entries(credits, {"seed-id": "Person"})
        self.assertEqual([entry["entityType"] for entry in entries], ["person", "group", "unknown", "person"])
        self.assertEqual(normalize_artist_type("Orchestra"), "group")
        self.assertEqual(normalize_artist_type("Person"), "person")

    def test_musicbrainz_recorded_at_relationship_supplies_candidate_session_date(self):
        recording_data = {"id": "recording-mbid", "relations": [
            {"type": "recorded at", "target-type": "place", "begin": "1958-10-30",
             "place": {"id": "place-mbid", "name": "Van Gelder Studio",
                       "area": {"name": "Hackensack, New Jersey"}}},
            {"type": "recording engineer", "target-type": "artist",
             "artist": {"id": "rudy-mbid", "name": "Rudy van Gelder", "type": "Person"}},
            {"type": "recorded at", "target-type": "place",
             "place": {"id": "place-unknown", "name": "Unknown Studio"}},
        ]}
        entries = recording_session_relationship_entries(recording_data)
        self.assertEqual(entries, [{
            "date": "1958-10-30", "date_precision": "day", "relationship": "recorded at",
            "target_type": "place", "venue": "Van Gelder Studio",
            "location": "Hackensack, New Jersey", "target_id": "place-mbid",
        }])
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        db.execute("INSERT INTO recording(id,canonical_title) VALUES(?,?)", ("rec", "Moanin'"))
        self.assertEqual(import_recording_session_relationships(db, "rec", recording_data), 1)
        self.assertEqual(db.execute(
            "SELECT recording_date,recording_date_precision FROM recording WHERE id='rec'"
        ).fetchone(), ("1958-10-30", "day"))
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM source_assertion WHERE field_name='recording_date'"
        ).fetchone()[0], 1)
        db.close()

    def test_instrument_named_recording_relationships_become_track_personnel(self):
        recording_data = {"id": "recording-mbid", "relations": [
            {"target-type": "artist", "type": "piano",
             "artist": {"id": "bill-mbid", "name": "Bill Evans", "type": "Person"}},
            {"target-type": "artist", "type": "double bass",
             "artist": {"id": "paul-mbid", "name": "Paul Chambers", "type": "Person"}},
            {"target-type": "artist", "type": "drums (drum set)",
             "artist": {"id": "jimmy-mbid", "name": "Jimmy Cobb", "type": "Person"}},
            {"target-type": "artist", "type": "recording engineer",
             "artist": {"id": "rudy-mbid", "name": "Rudy van Gelder", "type": "Person"}},
            {"target-type": "artist", "type": "composer",
             "artist": {"id": "miles-mbid", "name": "Miles Davis", "type": "Person"}},
        ]}
        entries = recording_personnel_relationship_entries(recording_data)
        self.assertEqual([(x["name"], x["instruments"]) for x in entries], [
            ("Bill Evans", ["piano"]),
            ("Paul Chambers", ["double bass"]),
            ("Jimmy Cobb", ["drums (drum set)"]),
        ])
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        db.execute("INSERT INTO recording(id,canonical_title) VALUES(?,?)", ("rec", "Kind of Blue"))
        self.assertEqual(import_recording_personnel_relationships(db, "rec", recording_data), 3)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_credit").fetchone()[0], 3)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_credit_instrument").fetchone()[0], 3)
        db.close()

    def test_recording_artist_group_is_not_inserted_as_a_performer(self):
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        db.execute("INSERT INTO recording(id,canonical_title) VALUES(?,?)", ("rec", "Waltz for Debby"))
        entries = artist_credit_entries([
            {"artist": {"id": "trio-mbid", "name": "Bill Evans Trio", "type": "Group"}},
            {"artist": {"id": "bill-mbid", "name": "Bill Evans", "type": "Person"}},
        ])
        self.assertEqual(import_recording_artist_credits(db, "rec", entries), 2)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_credit").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM musical_group").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT artist_type FROM recording_artist_credit ORDER BY display_order").fetchall(), [("group",), ("person",)])
        self.assertIsNotNone(db.execute("SELECT group_id FROM recording WHERE id='rec'").fetchone()[0])
        db.close()

    def test_exact_artist_resolution_does_not_accept_partial_name(self):
        results = [{"id": "1", "name": "Miles Davis Quartet", "type": "Group"}]
        self.assertIsNone(choose_exact_artist(results, "Miles Davis"))

    def test_exact_artist_prefers_person(self):
        results = [
            {"id": "group", "name": "Duke Ellington", "type": "Group"},
            {"id": "person", "name": "Duke Ellington", "type": "Person"},
        ]
        self.assertEqual(choose_exact_artist(results, "Duke Ellington")["id"], "person")

    def test_stable_ids_are_repeatable(self):
        self.assertEqual(stable_id("recording", "mbid"), stable_id("recording", "mbid"))

    def test_person_life_span_extracts_available_dates(self):
        from scripts.ingest_musicbrainz import person_life_span
        self.assertEqual(
            person_life_span({"life-span": {"begin": "1926-05-26", "end": "1991-09-28"}}),
            ("1926-05-26", "1991-09-28"),
        )
        self.assertEqual(person_life_span({}), (None, None))


    def test_extracts_composition_roles_from_recording_work_relations(self):
        recording = {
            "relations": [{
                "type": "performance",
                "target-type": "work",
                "work": {
                    "id": "work-mbid",
                    "title": "Blue Bossa",
                    "relations": [
                        {"type": "composer", "target-type": "artist",
                         "artist": {"id": "composer-mbid", "name": "Kenny Dorham"}},
                        {"type": "lyricist", "target-type": "artist",
                         "artist": {"id": "lyricist-mbid", "name": "Jon Hendricks"}},
                        {"type": "instrument arranger", "target-type": "artist",
                         "artist": {"id": "arranger-mbid", "name": "Example Arranger"}},
                    ],
                },
            }],
        }
        entries = work_relationship_entries(recording)
        self.assertEqual(entries[0]["title"], "Blue Bossa")
        self.assertEqual(
            [(credit["name"], credit["role"]) for credit in entries[0]["credits"]],
            [("Kenny Dorham", "composer"), ("Jon Hendricks", "lyricist")],
        )

    def test_imports_work_title_and_role_credits_as_candidates(self):
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        db.execute(
            "INSERT INTO recording(id,canonical_title,review_status) VALUES(?,?,?)",
            ("recording-local", "Blue Bossa", "candidate"),
        )
        recording = {
            "relations": [{
                "type": "performance",
                "target-type": "work",
                "work": {
                    "id": "work-mbid",
                    "title": "Blue Bossa",
                    "relations": [
                        {"type": "composer", "target-type": "artist",
                         "artist": {"id": "composer-mbid", "name": "Kenny Dorham"}},
                        {"type": "lyricist", "target-type": "artist",
                         "artist": {"id": "lyricist-mbid", "name": "Jon Hendricks"}},
                    ],
                },
            }],
        }
        self.assertEqual(import_work_relationships(db, "recording-local", recording), 1)
        self.assertEqual(
            db.execute("SELECT canonical_title FROM musical_work").fetchone()[0],
            "Blue Bossa",
        )
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM recording_work").fetchone()[0], 1
        )
        self.assertEqual(
            db.execute("SELECT role FROM work_credit ORDER BY role").fetchall(),
            [("composer",), ("lyricist",)],
        )
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM source_assertion WHERE entity_type='work'").fetchone()[0],
            3,
        )
        db.close()

    def test_artist_work_browse_links_composer_and_lyricist_to_recording(self):
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        db.execute("INSERT INTO recording(id,canonical_title) VALUES(?,?)", ("rec-local", "Blue Bossa"))
        db.execute(
            """INSERT INTO external_identifier
               (id,entity_type,entity_id,namespace,external_id,source_id)
               VALUES(?,?,?,?,?,?)""",
            ("xid-rec", "recording", "rec-local", "musicbrainz-recording", "rec-mbid", SOURCE_ID),
        )
        work = {
            "id": "work-mbid", "title": "Blue Bossa",
            "relations": [
                {"type": "composer", "target-type": "artist",
                 "artist": {"id": "kenny-mbid", "name": "Kenny Dorham"}},
                {"type": "lyricist", "target-type": "artist",
                 "artist": {"id": "jon-mbid", "name": "Jon Hendricks"}},
                {"type": "performance", "target-type": "recording",
                 "recording": {"id": "rec-mbid", "title": "Blue Bossa"}},
            ],
        }
        class FakeClient:
            def get(self, entity, params):
                self.entity, self.params = entity, params
                return {"works": [work], "work-count": 1}
        client = FakeClient()
        self.assertEqual(import_artist_work_relationships(db, client, "artist-mbid"), (1, 1))
        self.assertEqual(client.entity, "work")
        self.assertEqual(client.params["inc"], "artist-rels+recording-rels")
        self.assertEqual(
            db.execute("SELECT role FROM work_credit ORDER BY role").fetchall(),
            [("composer",), ("lyricist",)],
        )
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_work").fetchone()[0], 1)
        db.close()

    def test_imports_reused_isrc_for_each_recording(self):
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        db.executemany("INSERT INTO recording(id,canonical_title) VALUES(?,?)",
                       [("r1", "Song"), ("r2", "Song")])
        import_recording_identifiers(db, "r1", "mbid-1", ["usaaa1234567"])
        import_recording_identifiers(db, "r2", "mbid-2", ["USAAA1234567"])
        rows = db.execute("SELECT recording_id,external_id FROM recording_identifier_observation ORDER BY recording_id").fetchall()
        self.assertEqual(rows, [("r1", "USAAA1234567"), ("r2", "USAAA1234567")])
        db.close()

    def test_extracts_only_explicit_spotify_track_relationships(self):
        track_a = "4iV5W9uYEdYUVa79Axb7Rh"
        track_b = "6rqhFgbbKAM0q08w2f6l5q"
        recording = {
            "relations": [
                {"target-type": "url", "type": "free streaming", "url": {"resource": f"https://open.spotify.com/track/{track_a}?si=abc"}},
                {"target-type": "url", "type": "streaming", "url": {"resource": f"https://open.spotify.com/intl-us/track/{track_b}"}},
                {"target-type": "url", "type": "free streaming", "url": {"resource": f"spotify:track:{track_a}"}},
                {"target-type": "url", "url": {"resource": "https://open.spotify.com/album/1234567890123456789012"}},
                {"target-type": "url", "type": "official homepage", "url": {"resource": f"https://open.spotify.com/track/{track_a}"}},
                {"target-type": "url", "type": "free streaming", "url": {"resource": "https://example.org/track/1234567890123456789012"}},
                {"target-type": "recording", "url": {"resource": f"https://open.spotify.com/track/{track_a}"}},
            ],
        }
        self.assertEqual(spotify_track_ids_from_recording(recording), [track_a, track_b])

    def test_imports_musicbrainz_spotify_relationship_with_provenance(self):
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        db.execute("INSERT INTO recording(id,canonical_title) VALUES(?,?)", ("r-spotify", "So What"))
        track_id = "4iV5W9uYEdYUVa79Axb7Rh"
        count = import_recording_spotify_links(
            db, "r-spotify", "recording-mbid",
            {"relations": [{"target-type": "url", "type": "free streaming", "url": {"resource": f"https://open.spotify.com/track/{track_id}"}}]},
        )
        self.assertEqual(count, 1)
        self.assertEqual(
            db.execute(
                "SELECT namespace,external_id,source_id,source_url FROM recording_identifier_observation"
            ).fetchone(),
            ("spotify-track", track_id, SOURCE_ID, "https://musicbrainz.org/recording/recording-mbid"),
        )
        db.close()

    def test_registered_source_survives_later_transaction_rollback(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE source (
                id TEXT PRIMARY KEY, name TEXT, source_type TEXT, url TEXT,
                license_name TEXT, terms_url TEXT, attribution_text TEXT, notes TEXT
            );
        """)
        register_source(db)
        db.rollback()
        self.assertIsNotNone(db.execute("SELECT id FROM source WHERE id=?", (SOURCE_ID,)).fetchone())

    @patch("scripts.ingest_musicbrainz.time.sleep")
    @patch("scripts.ingest_musicbrainz.random.uniform", return_value=0)
    def test_retries_service_unavailable_then_succeeds(self, _jitter, _sleep):
        client = MusicBrainzClient(max_retries=2)
        unavailable = Mock(status_code=503, headers={})
        unavailable.raise_for_status.side_effect = requests.HTTPError("503")
        success = Mock(status_code=200)
        success.json.return_value = {"artists": []}
        client.session.get = Mock(side_effect=[unavailable, success])
        self.assertEqual(client.get("artist", {"query": "test"}), {"artists": []})
        self.assertEqual(client.session.get.call_count, 2)

    @patch("scripts.ingest_musicbrainz.time.sleep")
    def test_honors_retry_after_header(self, _sleep):
        response = Mock(headers={"Retry-After": "7"})
        self.assertEqual(MusicBrainzClient._retry_after(response), 7.0)


    def test_artist_work_browse_respects_configured_work_limit(self):
        class FakeClient:
            def __init__(self):
                self.calls = []
            def get(self, entity, params):
                self.calls.append((entity, dict(params)))
                count = params["limit"]
                return {"works": [{} for _ in range(count)], "work-count": 1000}
        db = sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql", encoding="utf-8").read())
        register_source(db)
        client = FakeClient()
        self.assertEqual(import_artist_work_relationships(db, client, "artist-mbid", 150), (150, 0))
        self.assertEqual([call[1]["limit"] for call in client.calls], [100, 50])
        self.assertEqual(len(client.calls), 2)
        disabled = FakeClient()
        self.assertEqual(import_artist_work_relationships(db, disabled, "artist-mbid", 0), (0, 0))
        self.assertEqual(disabled.calls, [])
        db.close()


if __name__ == "__main__":
    unittest.main()
