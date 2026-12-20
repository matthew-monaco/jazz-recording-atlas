"""Smoke tests the core SQLite schema and conservative recording-identity normalization pipeline."""

import sqlite3, unittest
from pathlib import Path
from scripts.normalize import normalize_text, duration_compatible, candidate_score
ROOT=Path(__file__).resolve().parents[1]
class PipelineTests(unittest.TestCase):
    def test_schema_initializes(self):
        db=sqlite3.connect(":memory:")
        db.executescript((ROOT/"data"/"schema.sql").read_text(encoding="utf-8"))
        names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"person","musical_work","recording","release","release_track","source_assertion","spotify_match"}.issubset(names))
    def test_schema_keeps_work_recording_release_distinct(self):
        db=sqlite3.connect(":memory:"); db.executescript((ROOT/"data"/"schema.sql").read_text(encoding="utf-8"))
        self.assertIsNotNone(db.execute("SELECT name FROM sqlite_master WHERE name='recording_work'").fetchone())
        self.assertIsNotNone(db.execute("SELECT name FROM sqlite_master WHERE name='release_track'").fetchone())
    def test_normalization(self):
        self.assertEqual(normalize_text("Dizzy Gillespie & His Orchestra"),"dizzy gillespie and his orchestra")
    def test_duration_tolerance(self):
        self.assertTrue(duration_compatible(180000,184000))
        self.assertFalse(duration_compatible(180000,190000))
    def test_candidate_score_is_bounded(self):
        score=candidate_score("So What","So What",180000,181000)
        self.assertGreaterEqual(score,0); self.assertLessEqual(score,1)
if __name__=="__main__": unittest.main()
