import sqlite3
import unittest
from unittest.mock import Mock, patch

import requests

from scripts.ingest_musicbrainz import (
    MusicBrainzClient, SOURCE_ID, artist_credit_entries, choose_exact_artist,
    register_source, stable_id,
)


class MusicBrainzIngestionTests(unittest.TestCase):
    def test_artist_credit_extracts_artist_and_ignores_join_phrase(self):
        credit = [
            {"artist": {"id": "abc", "name": "Miles Davis"}, "name": "Miles Davis"},
            {"joinphrase": " & "},
            {"artist": {"id": "def", "name": "Gil Evans"}, "name": "Gil Evans"},
        ]
        self.assertEqual(
            artist_credit_entries(credit),
            [{"id": "abc", "name": "Miles Davis"}, {"id": "def", "name": "Gil Evans"}],
        )

    def test_artist_credit_handles_missing_data(self):
        self.assertEqual(artist_credit_entries(None), [])
        self.assertEqual(artist_credit_entries([{"name": "Unknown"}]), [])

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


if __name__ == "__main__":
    unittest.main()
