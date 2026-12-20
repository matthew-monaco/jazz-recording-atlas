"""Tests for conservative session-to-track personnel inheritance."""
import json
import sqlite3
import unittest
from pathlib import Path

from scripts.infer_session_personnel import (
    excluded_for_track,
    infer_session_personnel,
    parse_roster,
)

ROOT = Path(__file__).resolve().parents[1]


class SessionPersonnelInferenceTests(unittest.TestCase):
    def test_parse_structured_roster(self):
        self.assertEqual(
            parse_roster(json.dumps([
                {"name": "Bill Evans", "instrument": "Piano"},
                {"name": "Scott LaFaro", "instrument": "Double Bass"},
                {"name": "Paul Motian", "instrument": "Drums"},
            ])),
            [
                {"name": "Bill Evans", "instrument": "Piano"},
                {"name": "Scott LaFaro", "instrument": "Double Bass"},
                {"name": "Paul Motian", "instrument": "Drums"},
            ],
        )

    def test_parse_delimited_roster(self):
        self.assertEqual(
            parse_roster("Bill Evans — piano; Scott LaFaro — bass"),
            [
                {"name": "Bill Evans", "instrument": "piano"},
                {"name": "Scott LaFaro", "instrument": "bass"},
            ],
        )

    def test_exception_requires_named_musician(self):
        self.assertTrue(excluded_for_track("Scott LaFaro", "Scott LaFaro absent from this track"))
        self.assertFalse(excluded_for_track("Bill Evans", "Scott LaFaro absent from this track"))
        self.assertFalse(excluded_for_track("Bill Evans", "Personnel listed for the session"))
        self.assertTrue(excluded_for_track("Scott LaFaro", "Scott LaFaro replaced by Chuck Israels"))
        self.assertFalse(excluded_for_track("Chuck Israels", "Scott LaFaro replaced by Chuck Israels"))
        self.assertTrue(excluded_for_track("Scott LaFaro", "Chuck Israels plays instead of Scott LaFaro"))
        self.assertFalse(excluded_for_track("Chuck Israels", "Chuck Israels plays instead of Scott LaFaro"))

    def test_roster_applies_only_to_assigned_tracks_and_respects_exceptions(self):
        db = sqlite3.connect(":memory:")
        db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        db.execute(
            "INSERT INTO source(id,name,source_type,url) VALUES('test-source','Test','other','https://example.org')"
        )
        db.execute(
            """INSERT INTO recording(id,canonical_title) VALUES
               ('rec-1','Track One'),('rec-2','Track Two'),('rec-3','Other Session Track')"""
        )
        roster = json.dumps([
            {"name": "Bill Evans", "instrument": "Piano"},
            {"name": "Scott LaFaro", "instrument": "Double Bass"},
            {"name": "Paul Motian", "instrument": "Drums"},
        ])
        db.execute(
            """INSERT INTO recording_session
               (id,source_id,source_url,source_locator,personnel_raw,confidence,review_status)
               VALUES('session-a','test-source','https://example.org/session-a','Session A',?,'high','candidate')""",
            (roster,),
        )
        db.execute(
            """INSERT INTO recording_session
               (id,source_id,source_url,source_locator,personnel_raw,confidence,review_status)
               VALUES('session-b','test-source','https://example.org/session-b','Session B',?,'high','candidate')""",
            (json.dumps([{"name": "Other Pianist", "instrument": "Piano"}]),),
        )
        db.execute(
            """INSERT INTO recording_session_track
               (id,session_id,recording_id,source_track_title,track_position,performance_notes,match_status)
               VALUES
               ('track-a1','session-a','rec-1','Track One','1',NULL,'candidate'),
               ('track-a2','session-a','rec-2','Track Two','2','Scott LaFaro absent from this track','candidate'),
               ('track-b1','session-b','rec-3','Other Session Track','1',NULL,'candidate')"""
        )
        result = infer_session_personnel(db)
        self.assertEqual(result["assigned_tracks"], 3)
        names = {
            recording_id: {
                row[0] for row in db.execute(
                    """SELECT p.canonical_name FROM recording_credit c
                       JOIN person p ON p.id=c.person_id
                       WHERE c.recording_id=? AND c.credit_type='performer'""",
                    (recording_id,),
                )
            }
            for recording_id in ("rec-1", "rec-2", "rec-3")
        }
        self.assertEqual(names["rec-1"], {"Bill Evans", "Scott LaFaro", "Paul Motian"})
        self.assertEqual(names["rec-2"], {"Bill Evans", "Paul Motian"})
        self.assertEqual(names["rec-3"], {"Other Pianist"})
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM source_assertion WHERE field_name='session_inherited_performer'").fetchone()[0],
            6,
        )
        # Re-running is idempotent: it must not duplicate candidate credits.
        infer_session_personnel(db)
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM recording_credit WHERE credit_type='performer'").fetchone()[0],
            6,
        )


if __name__ == "__main__":
    unittest.main()
