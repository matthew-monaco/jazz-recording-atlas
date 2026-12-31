import sqlite3
import unittest
from pathlib import Path

from scripts.audit_cross_catalogue_matches import build_report, load_catalogues


class CrossCatalogueAuditTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        self.db.executescript(schema.read_text(encoding="utf-8"))
        self.db.execute(
            """INSERT INTO recording(id,canonical_title,duration_ms,recording_date)
               VALUES('mb-1','Round Midnight',180000,'1956')"""
        )
        self.db.execute(
            """INSERT INTO release(id,title,discogs_release_id)
               VALUES('dg-release','Jazz Album','12345')"""
        )
        self.db.execute(
            """INSERT INTO release_track
               (id,release_id,track_number,position,track_title,duration_ms)
               VALUES('dg-track','dg-release',1,'A1',"'Round Midnite",183000)"""
        )
        self.db.execute(
            """INSERT INTO person(id,canonical_name) VALUES('p1','Thelonious Monk')"""
        )
        self.db.execute(
            """INSERT INTO recording_artist_credit
               (id,recording_id,artist_mbid,credited_name,artist_type,person_id)
               VALUES('mb-ac','mb-1','mb-artist','Thelonious Monk','person','p1')"""
        )
        self.db.execute(
            """INSERT INTO release_track_artist_credit
               (id,release_track_id,discogs_artist_id,credited_name,display_order)
               VALUES('dg-ac','dg-track','discogs-artist','Thelonious Monk',1)"""
        )

    def tearDown(self):
        self.db.close()

    def test_uses_track_artist_credit_and_recording_date(self):
        tracks, recordings = load_catalogues(self.db)
        self.assertEqual(tracks[0]["artists"], ["Thelonious Monk"])
        self.assertEqual(tracks[0]["artist_credit_scope"], "track")
        self.assertEqual(recordings[0]["recording_date"], "1956")
        report = build_report(tracks, recordings)
        self.assertEqual(report["candidatePairCount"], 1)
        self.assertEqual(report["pairs"][0]["classification"], "high_confidence_candidate")
        self.assertEqual(report["automaticLinksApplied"], 0)

    def test_album_artist_is_marked_as_weaker_fallback(self):
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES('discogs-data-dump','Discogs','database')"
        )
        self.db.execute(
            """INSERT INTO release_source_artist_credit
               (id,release_id,source_id,source_artist_id,credited_name,display_order)
               VALUES('release-ac','dg-release','discogs-data-dump','discogs-album-artist',
                      'Thelonious Monk',1)"""
        )
        tracks, _ = load_catalogues(self.db)
        self.assertEqual(tracks[0]["artist_credit_scope"], "track")
        self.db.execute("DELETE FROM release_track_artist_credit WHERE id='dg-ac'")
        tracks, recordings = load_catalogues(self.db)
        self.assertEqual(tracks[0]["artist_credit_scope"], "release_fallback")
        report = build_report(tracks, recordings)
        self.assertEqual(report["candidatePairCount"], 0)
        self.db.execute("UPDATE release_track SET track_title='Round Midnight' WHERE id='dg-track'")
        tracks, recordings = load_catalogues(self.db)
        report = build_report(tracks, recordings)
        self.assertEqual(report["candidatePairCount"], 1)
        self.assertEqual(report["pairs"][0]["classification"], "review_candidate")
        self.assertEqual(report["pairs"][0]["artistCreditScope"], "release_fallback")


if __name__ == "__main__":
    unittest.main()
