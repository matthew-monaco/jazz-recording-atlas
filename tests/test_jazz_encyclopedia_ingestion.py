"""Tests preservation of source-row identity, session grouping, and uncertainty in Jazz Encyclopedia imports."""

import sqlite3
import unittest
import tempfile
import sys
from unittest.mock import patch
from pathlib import Path

from scripts.ingest_jazz_encyclopedia import import_csv_text, parse_personnel, parse_recording_date, main

ROOT = Path(__file__).resolve().parents[1]


class JazzEncyclopediaIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_date_parser_preserves_approximation_and_ranges(self):
        self.assertEqual(parse_recording_date("31/05/1917"), ("1917-05-31", "day", "medium"))
        self.assertEqual(parse_recording_date("December, 1924"), ("1924-12", "month", "medium"))
        self.assertEqual(parse_recording_date("ca. September 1924"), ("1924-09", "month", "low"))
        self.assertEqual(parse_recording_date("17.- 22.1.1924"), (None, "unknown", "unknown"))

    def test_personnel_parser_keeps_abbreviations_and_uncertainty(self):
        parsed = parse_personnel("Nick LaRocca (c), Eddie Edwards (tb), ?Ed Anderson (p).")
        self.assertEqual([(x["name"], x["instrument_abbreviation"]) for x in parsed],
                         [("Nick LaRocca", "c"), ("Eddie Edwards", "tb"), ("Ed Anderson", "p")])
        self.assertEqual(parsed[-1]["confidence"], "low")

    def test_csv_import_groups_sessions_and_creates_candidate_performances(self):
        csv_text = """Track,CD,Boxnumber,Title,Composer,Artist,Aufnahmeort,Aufnahmedatum,Besetzung
CD 1,,,Band A,,,,,
1,1,232093,Blue Tune,(Composer A),Band A,New York,31/05/1917,"Nick A (c), Person B (p)."
2,1,232093,Red Tune,(Composer B),Band A,New York,31/05/1917,"Nick A (c), Person B (p)."
3,1,232093,Other Tune,(Composer C),Band B,Chicago,ca. September 1924,"Person C (ts), Person D (d)."
CD 2,,,Band C,,,,,
1,2,232093,Another Tune,(Composer D),Band C,Chicago,12/04/1925,"Person E (p), Person F (d)."
"""
        result = import_csv_text(self.db, csv_text, "https://example.org/permission-confirmation")
        self.db.commit()
        self.assertEqual(result["source_rows"], 4)
        source_notes = self.db.execute("SELECT notes FROM source WHERE id='dig-that-lick-jazz-encyclopedia'").fetchone()[0]
        self.assertIn("permission-confirmation", source_notes)
        self.assertEqual(result["recordings"], 4)
        self.assertEqual(result["sessions"], 3)
        self.assertEqual(result["release_tracks"], 4)
        self.assertEqual(result["session_tracks"], 4)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording").fetchone()[0], 4)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_session").fetchone()[0], 3)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_credit").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_track WHERE recording_id IS NOT NULL").fetchone()[0], 4)
        self.assertEqual(self.db.execute("SELECT recording_date FROM recording WHERE canonical_title='Other Tune'").fetchone()[0], "1924-09")
        self.assertEqual(self.db.execute("SELECT recording_date_confidence FROM recording WHERE canonical_title='Other Tune'").fetchone()[0], "low")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM source_assertion WHERE field_name='personnel_raw'").fetchone()[0], 4)


    def test_import_requires_permission_reference(self):
        with self.assertRaises(PermissionError):
            import_csv_text(self.db, "Track,CD,Boxnumber,Title\n", "")

    def test_cli_is_disabled_without_permission_and_makes_no_database(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "should-not-exist.sqlite3"
            with patch.object(sys, "argv", ["ingest_jazz_encyclopedia.py", "--db", str(db_path)]):
                main()
            self.assertFalse(db_path.exists())
