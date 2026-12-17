import unittest
from scripts.ingest_musicbrainz import artist_credit_entries, choose_exact_artist, stable_id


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


if __name__ == "__main__":
    unittest.main()
