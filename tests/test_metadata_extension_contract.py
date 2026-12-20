"""Regression tests for stable core metadata and additive session extensions."""
import sqlite3
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class MetadataExtensionContractTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_personnel_and_session_links_extend_without_replacing_discography(self):
        db = self.db
        db.execute(
            "INSERT INTO source(id,name,source_type) VALUES('src','Test source','other')"
        )
        db.execute("INSERT INTO person(id,canonical_name) VALUES('p1','John Coltrane')")
        db.execute("INSERT INTO musical_group(id,name) VALUES('g1','Miles Davis Quintet')")
        db.execute(
            "INSERT INTO recording(id,canonical_title,duration_ms) VALUES('rec1','So What',545000)"
        )
        db.execute(
            """INSERT INTO recording_artist_credit
               (id,recording_id,artist_mbid,credited_name,artist_type,group_id)
               VALUES('artist1','rec1','mbid-group','Miles Davis','group','g1')"""
        )
        db.execute(
            """INSERT INTO release(id,title,release_date,release_date_precision)
               VALUES('rel1','Kind of Blue','1959','year')"""
        )
        db.execute(
            """INSERT INTO release_track
               (id,release_id,recording_id,track_number,track_title,duration_ms)
               VALUES('rt1','rel1','rec1',1,'So What',545000)"""
        )
        db.execute(
            """INSERT INTO recording_credit
               (id,recording_id,person_id,credit_type,credited_as)
               VALUES('personnel1','rec1','p1','performer','tenor saxophone')"""
        )
        db.execute(
            """INSERT INTO recording_session
               (id,source_id,source_url,source_locator,session_date,session_date_precision)
               VALUES('session1','src','https://example.test/source','page 1','1959-03-02','day')"""
        )
        db.execute(
            """INSERT INTO recording_session_track
               (id,session_id,recording_id,source_track_title,match_status)
               VALUES('session-track1','session1','rec1','So What','candidate')"""
        )

        core = db.execute(
            """SELECT r.canonical_title, r.duration_ms, rac.credited_name,
                      rel.title, rel.release_date, rt.track_title, rt.duration_ms
               FROM recording r
               JOIN recording_artist_credit rac ON rac.recording_id=r.id
               JOIN release_track rt ON rt.recording_id=r.id
               JOIN release rel ON rel.id=rt.release_id
               WHERE r.id='rec1'"""
        ).fetchone()
        self.assertEqual(
            core,
            ('So What', 545000, 'Miles Davis', 'Kind of Blue', '1959', 'So What', 545000),
        )

        # Personnel and session data are separately linked; adding them did not
        # rewrite the artist, title, release year, or release-track duration.
        self.assertEqual(
            db.execute(
                "SELECT person_id,credit_type FROM recording_credit WHERE recording_id='rec1'"
            ).fetchone(),
            ('p1', 'performer'),
        )
        self.assertEqual(
            db.execute(
                "SELECT session_date FROM recording_session_track st "
                "JOIN recording_session s ON s.id=st.session_id WHERE st.recording_id='rec1'"
            ).fetchone(),
            ('1959-03-02',),
        )
        self.assertEqual(
            db.execute("SELECT release_date FROM release WHERE id='rel1'").fetchone(),
            ('1959',),
        )

    def test_release_year_and_session_date_are_distinct_fields(self):
        columns = {
            row[1] for row in self.db.execute("PRAGMA table_info(release)")
        }
        session_columns = {
            row[1] for row in self.db.execute("PRAGMA table_info(recording_session)")
        }
        self.assertIn("release_date", columns)
        self.assertIn("session_date", session_columns)
        self.assertNotIn("session_date", columns)
        self.assertNotIn("release_date", session_columns)


if __name__ == "__main__":
    unittest.main()
