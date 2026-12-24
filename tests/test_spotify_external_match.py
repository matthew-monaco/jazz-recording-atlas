import unittest
from unittest.mock import Mock

from scripts.spotify_external_match import (
    external_spotify_candidates, find_spotify_id, provider_identity_ok,
    spotify_id_from,
)


class SpotifyExternalMatchTests(unittest.TestCase):
    def setUp(self):
        self.track = {
            "title": "My Foolish Heart",
            "artist": "Bill Evans Trio",
            "artist_credits": [{"name": "Bill Evans Trio"}],
            "duration_ms": 298000,
            "isrcs": ["USF186100091"],
        }

    def test_extracts_spotify_ids_from_uri_and_url(self):
        expected = "A" * 22
        self.assertEqual(spotify_id_from("spotify:track:" + expected), expected)
        self.assertEqual(spotify_id_from("https://open.spotify.com/track/" + expected), expected)
        self.assertIsNone(spotify_id_from("https://open.spotify.com/album/" + expected))

    def test_provider_identity_requires_title_artist_isrc_and_duration(self):
        candidate = {
            "title": "My Foolish Heart",
            "artists": [{"name": "Bill Evans Trio"}],
            "duration_ms": 298000,
            "isrc": "USF186100091",
        }
        self.assertTrue(provider_identity_ok(self.track, candidate)[0])
        self.assertFalse(provider_identity_ok(
            self.track, {**candidate, "isrc": "GBXXX0000000"})[0])
        self.assertFalse(provider_identity_ok(
            self.track, {**candidate, "duration_ms": 320000})[0])

    def test_provider_link_ids_require_spotify_platform_context(self):
        spotify = "B" * 22
        links = [{"source": "spotify", "id": spotify}, {"source": "deezer", "id": "123"}]
        self.assertEqual(find_spotify_id(links), spotify)

    def test_missing_provider_keys_are_recorded_not_treated_as_failure(self):
        result = external_spotify_candidates(self.track, Mock())
        self.assertEqual({x["status"] for x in result}, {"not_configured"})


if __name__ == "__main__":
    unittest.main()
