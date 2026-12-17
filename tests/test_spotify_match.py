import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.spotify_match import (
    apply_cache, load_cache, normalize, query_for, save_cache, score_track,
    spotify_get, run_matching, SpotifyQuotaExceeded,
)


class SpotifyMatchingTests(unittest.TestCase):
    def test_normalize_and_score_exact_track(self):
        self.assertEqual(normalize("Naná Vasconcelos"), "nana vasconcelos")
        recording = {"title": "So What", "duration_ms": 562000, "artists": ["Miles Davis"]}
        candidate = {
            "name": "So What", "duration_ms": 562000,
            "artists": [{"name": "Miles Davis"}],
        }
        self.assertEqual(score_track(recording, candidate), 1.0)

    def test_duration_and_artist_mismatch_reduce_score(self):
        recording = {"title": "So What", "duration_ms": 562000, "artists": ["Miles Davis"]}
        candidate = {
            "name": "So What", "duration_ms": 590000,
            "artists": [{"name": "John Coltrane"}],
        }
        self.assertLess(score_track(recording, candidate), 0.8)

    def test_query_uses_primary_artist_credit(self):
        self.assertEqual(
            query_for("So What", ["Miles Davis"]),
            'track:"So What" artist:"Miles Davis"',
        )
        self.assertEqual(query_for("So What", []), 'track:"So What"')

    def test_cache_round_trip_and_upsert(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "matches.json"
            matches = {"recording-1": {"status": "matched", "trackId": "abc"}}
            save_cache(path, matches)
            self.assertEqual(load_cache(path), matches)
            db = sqlite3.connect(":memory:")
            db.executescript("""
                CREATE TABLE recording(id TEXT PRIMARY KEY);
                CREATE TABLE spotify_match(
                    recording_id TEXT PRIMARY KEY REFERENCES recording(id),
                    spotify_track_id TEXT,spotify_uri TEXT,spotify_url TEXT,
                    match_status TEXT,match_score REAL,matched_at TEXT,query_used TEXT,notes TEXT
                );
                INSERT INTO recording VALUES('recording-1');
            """)
            apply_cache(db, matches)
            self.assertEqual(
                db.execute("SELECT spotify_track_id,match_status FROM spotify_match").fetchone(),
                ("abc", "matched"),
            )

    def test_rate_limit_respects_retry_after(self):
        response_429 = Mock(status_code=429, headers={"Retry-After": "0"})
        response_ok = Mock(status_code=200)
        session = Mock()
        session.get.side_effect = [response_429, response_ok]
        response = spotify_get(session, "https://api.spotify.com/v1/search", {}, {})
        self.assertIs(response, response_ok)

    def test_quota_exhaustion_stops_matching_and_saves_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "matches.json"
            db = sqlite3.connect(":memory:")
            with patch("scripts.spotify_match.recording_rows", return_value=[{"id": "r1"}]), \
                 patch("scripts.spotify_match.match_one", side_effect=SpotifyQuotaExceeded("quota exceeded")):
                self.assertEqual(run_matching(db, Mock(), "token", path, limit=1), (0, 0))
            self.assertEqual(load_cache(path), {})
            self.assertTrue(path.exists())
            db.close()

    def test_quota_exceeded_is_not_retried(self):
        response = Mock(status_code=429, headers={"Retry-After": "1"})
        response.json.return_value = {"error": {"reason": "QUOTA_EXCEEDED"}}
        session = Mock()
        session.get.return_value = response
        with self.assertRaisesRegex(RuntimeError, "quota exceeded"):
            spotify_get(session, "https://api.spotify.com/v1/search", {}, {})


if __name__ == "__main__":
    unittest.main()
