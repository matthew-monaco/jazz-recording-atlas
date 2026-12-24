"""Tests cached Spotify matching, candidate confidence, and safe handling of external track metadata."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.spotify_match import (
    apply_cache, invalidate_stale_isrc_matches, load_cache, normalize, query_for, query_for_isrc, match_one, save_cache, score_track,
    spotify_get, get_token, run_matching, SpotifyQuotaExceeded, SpotifyRateLimitDeferred,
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
                self.assertEqual(run_matching(db, Mock(), "token", path, limit=1), (0, 0, True))
            self.assertEqual(load_cache(path), {})
            self.assertTrue(path.exists())
            db.close()

    def test_long_retry_after_is_deferred_without_sleeping_or_retrying(self):
        response = Mock(status_code=429, headers={"Retry-After":"3600"})
        response.json.return_value = {"error":{"reason":"RATE_LIMITED"}}
        session = Mock()
        session.get.return_value = response
        with self.assertRaises(SpotifyRateLimitDeferred):
            spotify_get(session, "https://api.spotify.com/v1/search", {}, {})
        self.assertEqual(session.get.call_count, 1)

    def test_token_endpoint_quota_exhaustion_is_reported_clearly(self):
        response = Mock(status_code=429, headers={"Retry-After":"1"})
        response.json.return_value = {"error":{"reason":"QUOTA_EXCEEDED"}}
        session = Mock()
        session.post.return_value = response
        with self.assertRaisesRegex(SpotifyQuotaExceeded, "quota exceeded"):
            get_token(session, "client", "secret")
        self.assertEqual(session.post.call_count, 1)

    def test_quota_exceeded_is_not_retried(self):
        response = Mock(status_code=429, headers={"Retry-After": "1"})
        response.json.return_value = {"error": {"reason": "QUOTA_EXCEEDED"}}
        session = Mock()
        session.get.return_value = response
        with self.assertRaisesRegex(RuntimeError, "quota exceeded"):
            spotify_get(session, "https://api.spotify.com/v1/search", {}, {})



    def test_isrc_query_is_normalized_and_validated(self):
        self.assertEqual(query_for_isrc("US-S1Z-99-00001"), "isrc:USS1Z9900001")
        with self.assertRaises(ValueError):
            query_for_isrc("not-an-isrc")

    def test_match_prefers_musicbrainz_isrc(self):
        row = {
            "id": "r1", "canonical_title": "So What", "duration_ms": 562000,
            "artist_names": "Miles Davis", "isrcs": "USSM19901234",
        }
        candidate = {
            "id": "spotify-1", "name": "So What", "duration_ms": 562000,
            "artists": [{"name": "Miles Davis"}],
            "external_ids": {"isrc": "USSM19901234"},
            "uri": "spotify:track:spotify-1",
            "external_urls": {"spotify": "https://open.spotify.com/track/spotify-1"},
        }
        response = Mock()
        response.json.return_value = {"tracks": {"items": [candidate]}}
        with patch("scripts.spotify_match.spotify_get", return_value=response) as get:
            with patch("scripts.spotify_match.time.sleep"):
                result = match_one(Mock(), {}, row, pause=0)
        self.assertEqual(get.call_args.args[3]["q"], "isrc:USSM19901234")
        self.assertEqual(result["status"], "matched")
        self.assertIn("Exact MusicBrainz ISRC", result["notes"])

    def test_default_matcher_pages_search_results_before_auto_matching(self):
        row={"id":"paged","canonical_title":"Totem Pole","duration_ms":614946,
             "artist_names":"Lee Morgan","isrcs":""}
        first=[{"id":f"other-{i}","name":f"Other Track {i}","duration_ms":614946,
                "artists":[{"name":"Lee Morgan"}]} for i in range(50)]
        target={"id":"spotify-target","name":"Totem Pole","duration_ms":622000,
                "artists":[{"name":"Lee Morgan"}],"external_ids":{}}
        pages=[Mock(),Mock()]
        pages[0].json.return_value={"tracks":{"items":first,"total":51,"next":"next"}}
        pages[1].json.return_value={"tracks":{"items":[target],"total":51,"next":None}}
        with patch("scripts.spotify_match.spotify_get",side_effect=pages) as get:
            with patch("scripts.spotify_match.time.sleep"):
                result=match_one(Mock(),{},row,pause=0)
        self.assertEqual(result["status"],"matched")
        self.assertEqual(result["trackId"],"spotify-target")
        self.assertEqual(get.call_count,2)
        self.assertEqual(get.call_args_list[1].args[3]["offset"],50)

    def test_default_matcher_searches_rvg_suffix_normalized_title(self):
        row = {
            "id": "rvg", "canonical_title": "Totem Pole - Rudy Van Gelder Edition / Remastered 1999",
            "duration_ms": 614946, "artist_names": "Lee Morgan", "isrcs": "",
        }
        candidate = {
            "id": "spotify-rvg", "name": "Totem Pole", "duration_ms": 622000,
            "artists": [{"name": "Lee Morgan"}], "external_ids": {},
        }
        response = Mock()
        response.json.return_value = {"tracks": {"items": [candidate]}}
        with patch("scripts.spotify_match.spotify_get", return_value=response) as get:
            with patch("scripts.spotify_match.time.sleep"):
                result = match_one(Mock(), {}, row, pause=0)
        self.assertEqual(get.call_args.args[3]["q"],
                         'track:"Totem Pole - Rudy Van Gelder Edition / Remastered 1999" artist:"Lee Morgan"')
        self.assertEqual(result["status"], "matched")

    def test_isrc_search_falls_back_to_title_artist(self):
        row = {
            "id": "r2", "canonical_title": "Blue Train", "duration_ms": 640000,
            "artist_names": "John Coltrane", "isrcs": "USABC1234567",
        }
        empty = Mock()
        empty.json.return_value = {"tracks": {"items": []}}
        candidate = {
            "id": "spotify-2", "name": "Blue Train", "duration_ms": 640000,
            "artists": [{"name": "John Coltrane"}],
            "external_ids": {"isrc": "OTHER1234567"},
        }
        found = Mock()
        found.json.return_value = {"tracks": {"items": [candidate]}}
        with patch("scripts.spotify_match.spotify_get", side_effect=[empty, found]) as get:
            with patch("scripts.spotify_match.time.sleep"):
                result = match_one(Mock(), {}, row, pause=0)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[3]["q"], 'track:"Blue Train" artist:"John Coltrane"')
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("did not expose a matching ISRC", result["notes"])


    def test_old_title_only_misses_are_retried_when_musicbrainz_adds_isrc(self):
        from scripts.spotify_match import recording_rows

        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE recording(
                id TEXT PRIMARY KEY, canonical_title TEXT, duration_ms INTEGER,
                review_status TEXT
            );
            CREATE TABLE recording_artist_credit(recording_id TEXT, credited_name TEXT);
            CREATE TABLE recording_identifier_observation(
                recording_id TEXT, namespace TEXT, external_id TEXT
            );
            CREATE TABLE spotify_match(
                recording_id TEXT, match_status TEXT, query_used TEXT
            );
            INSERT INTO recording VALUES
                ('retry', 'Blue Train', 640000, 'candidate'),
                ('done-isrc', 'Giant Steps', 280000, 'candidate'),
                ('done-match', 'Naima', 260000, 'candidate'),
                ('no-isrc', 'Impressions', 260000, 'candidate'),
                ('linked', 'A Love Supreme', 720000, 'candidate'),
                ('ambiguous', 'So What', 560000, 'candidate');
            INSERT INTO recording_artist_credit VALUES
                ('retry', 'John Coltrane'),
                ('done-isrc', 'John Coltrane'),
                ('done-match', 'John Coltrane'),
                ('no-isrc', 'John Coltrane'),
                ('linked', 'John Coltrane'),
                ('ambiguous', 'Miles Davis');
            INSERT INTO recording_identifier_observation VALUES
                ('retry', 'isrc', 'USABC1234567'),
                ('done-isrc', 'isrc', 'USDEF1234567'),
                ('linked', 'spotify-track', '4iV5W9uYEdYUVa79Axb7Rh'),
                ('ambiguous', 'spotify-track', '4iV5W9uYEdYUVa79Axb7Rh'),
                ('ambiguous', 'spotify-track', '6rqhFgbbKAM0q08w2f6l5q');
            INSERT INTO spotify_match VALUES
                ('retry', 'not_found', 'track:"Blue Train" artist:"John Coltrane"'),
                ('done-isrc', 'not_found', 'isrc:USDEF1234567'),
                ('done-match', 'matched', 'isrc:USGHI1234567'),
                ('no-isrc', 'not_found', 'track:"Impressions" artist:"John Coltrane"');
        """)
        self.assertEqual([row["id"] for row in recording_rows(db, None)], ["retry"])
        db.close()


    def test_cached_matches_are_invalidated_when_musicbrainz_isrc_changes(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE recording_identifier_observation(
                recording_id TEXT, namespace TEXT, external_id TEXT
            );
            CREATE TABLE spotify_match(recording_id TEXT);
            INSERT INTO recording_identifier_observation VALUES
                ('title-only', 'isrc', 'USABC1234567'),
                ('old-isrc', 'isrc', 'USDEF1234567'),
                ('fallback', 'isrc', 'USJKL1234567'),
                ('exact-isrc', 'isrc', 'USGHI1234567');
            INSERT INTO spotify_match VALUES
                ('title-only'), ('old-isrc'), ('fallback'), ('exact-isrc');
        """)
        matches = {
            "title-only": {"status": "matched", "query": 'track:"Blue Train" artist:"John Coltrane"'},
            "old-isrc": {"status": "matched", "query": "isrc:USOLD1234567"},
            "fallback": {"status": "matched", "query": 'isrc:USJKL1234567 -> track:"Blue Train" artist:"John Coltrane"'},
            "exact-isrc": {"status": "matched", "query": "isrc:USGHI1234567"},
        }

        invalidated = invalidate_stale_isrc_matches(db, matches)

        self.assertEqual(invalidated, 3)
        self.assertEqual(set(matches), {"exact-isrc"})
        self.assertEqual(
            {row[0] for row in db.execute("SELECT recording_id FROM spotify_match")},
            {"exact-isrc"},
        )
        db.close()

if __name__ == "__main__":
    unittest.main()
