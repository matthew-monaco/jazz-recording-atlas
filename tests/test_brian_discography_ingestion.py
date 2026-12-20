"""Tests BRIAN report parsing and safe linking of session-scoped personnel to candidate recordings."""

import sqlite3
import json
import tempfile
from unittest.mock import patch
import unittest

from scripts.ingest_brian_discographies import (
    candidate_recording_matches,
    date_iso,
    date_precision,
    extract_personnel_names,
    html_to_lines,
    import_sessions,
    parse_performance_line,
    parse_report_lines,
    parse_intro_metadata,
    intro_url_from_html,
    main,
)
from scripts.ingest_musicbrainz import stable_id
from pathlib import Path


class BrianDiscographyIngestionTests(unittest.TestCase):
    def test_html_lines_keep_session_fields_and_performances(self):
        html = """
        <html><body><h1>Test Discography</h1>
        <p>Date: February 21, 1961<br>Location: Medallion Studio, Newark, NJ<br>
        Label: Savoy</p>
        <p>Bill Barron (ldr), Bill Barron (ts), Ted Curson (t), Kenny Barron (p)</p>
        <p>a. | 01 | Blast Off - 9:36 (Bill Barron)</p>
        <p>Savoy LP 12: MG 12160 - The Tenor Stylings Of Bill Barron</p>
        <p>b. | 02 | Fox Hunt - 7:06 (Bill Barron)</p>
        <p>Personnel is speculative.</p>
        </body></html>
        """
        sessions = parse_report_lines(html_to_lines(html), "https://jazzdiscography.com/Artists/Test/test-disc.php")
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["date"], "1961-02-21")
        self.assertEqual(sessions[0]["date_precision"], "day")
        self.assertEqual(sessions[0]["location"], "Medallion Studio, Newark, NJ")
        self.assertEqual(len(sessions[0]["tracks"]), 2)
        self.assertEqual(sessions[0]["tracks"][0]["source_track_title"], "Blast Off")
        self.assertEqual(sessions[0]["tracks"][0]["duration_ms"], 576000)
        self.assertEqual(sessions[0]["tracks"][0]["issue_text"], ["Savoy LP 12: MG 12160 - The Tenor Stylings Of Bill Barron"])
        self.assertEqual(sessions[0]["confidence"], "low")

    def test_performance_line_composer_and_duration(self):
        track = parse_performance_line("a. | a-01 | Revelation(Kenny Barron) / arr: Kenny Barron - 5:53 Atlantic CD")
        self.assertEqual(track["source_track_title"], "Revelation(Kenny Barron)")
        self.assertEqual(track["duration_ms"], 353000)
        self.assertIsNone(track["composer_text"])

    def test_date_precision_preserves_approximation_as_low_precision(self):
        self.assertEqual(date_precision("1963"), "year")
        self.assertEqual(date_iso("April 1961"), "1961-04")
        self.assertEqual(date_iso("9/9/1958"), "1958-09-09")
        self.assertEqual(date_iso("7/1963"), "1963-07")
        self.assertEqual(date_precision("9/9/1958"), "day")
        self.assertEqual(date_precision("ca. 1963"), "unknown")
        self.assertIsNone(date_iso("ca. 1963"))

    def test_personnel_extraction(self):
        names = extract_personnel_names("Bill Barron (ts), Ted Curson (t), Kenny Barron (p)")
        self.assertIn("bill barron", names)
        self.assertIn("kenny barron", names)

    def test_candidate_match_requires_exact_title_and_personnel_overlap(self):
        db = sqlite3.connect(":memory:")
        db.executescript(Path("data/schema.sql").read_text())
        db.execute("INSERT INTO person(id,canonical_name) VALUES('p1','Bill Barron')")
        db.execute("INSERT INTO recording(id,canonical_title,recording_date) VALUES('r1','Blast Off','1961-02-21')")
        db.execute(
            "INSERT INTO recording_credit(id,recording_id,person_id,credit_type) VALUES('c1','r1','p1','performer')"
        )
        matches = candidate_recording_matches(db, "Blast Off", "1961", {"bill barron"})
        self.assertEqual(matches, [("r1", 1)])
        self.assertEqual(candidate_recording_matches(db, "Blast Off", "1961", {"ted curson"}), [])
        self.assertEqual(candidate_recording_matches(db, "Blast Off", "1962", {"bill barron"}), [])

    def test_import_persists_session_scope_and_candidate_assertions_only(self):
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(Path("data/schema.sql").read_text())
        db.execute("INSERT INTO person(id,canonical_name) VALUES('p1','Bill Barron')")
        db.execute("INSERT INTO recording(id,canonical_title) VALUES('r1','Blast Off')")
        db.execute(
            "INSERT INTO recording_credit(id,recording_id,person_id,credit_type) VALUES('c1','r1','p1','performer')"
        )
        session = {
            "source_url": "https://jazzdiscography.com/Artists/Test/test-disc.php",
            "source_locator": "session-1",
            "leader": "Bill Barron",
            "date": "1961-02-21",
            "date_precision": "day",
            "location": "Medallion Studio, Newark, NJ",
            "label": "Savoy",
            "personnel_raw": "Bill Barron (ldr), Bill Barron (ts), Ted Curson (t)",
            "notes": [],
            "report_metadata": {"compiler": "Michael Fitzgerald", "bibliography": ["Tom Lord"]},
            "confidence": "medium",
            "tracks": [{
                "track_position": "a",
                "source_track_title": "Blast Off",
                "duration_ms": 576000,
                "composer_text": "Bill Barron",
                "matrix_text": "a-01",
                "issue_text": ["Savoy LP 12: MG 12160"],
                "line_number": 5,
            }],
        }
        stats = import_sessions(db, [session])
        self.assertEqual(stats["candidate_links"], 1)
        self.assertEqual(db.execute("SELECT count(*) FROM recording_session").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT count(*) FROM recording_session_track WHERE match_status='candidate'").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT count(*) FROM source_assertion WHERE assertion_status='candidate'").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT count(*) FROM recording_credit WHERE recording_id='r1'").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT personnel_raw FROM recording_session").fetchone()[0], session["personnel_raw"])
        self.assertEqual(db.execute("SELECT recording_date,duration_ms FROM recording WHERE id=?", ("r1",)).fetchone(), (None, None))
        self.assertEqual(json.loads(db.execute("SELECT report_metadata FROM recording_session").fetchone()[0])["compiler"], "Michael Fitzgerald")
        track_row = db.execute("SELECT matrix_text,issue_text FROM recording_session_track").fetchone()
        self.assertEqual(track_row[0], "a-01")
        self.assertEqual(track_row[1], '["Savoy LP 12: MG 12160"]')

    def test_multi_track_roster_notes_stay_at_session_scope(self):
        lines = [
            "Date: June 5, 1961",
            "Location: Medallion Studios, Newark, NJ",
            "Label: Savoy",
            "Bill Barron (ldr), Bill Barron (ts), Ted Curson (t)",
            "a. | a-01 | Men At Work - 6:43 (Bill Barron)",
            "b. | a-02 | Tone Colors - 7:40 (Bill Barron)",
            "Ted Curson (t) on a-b.",
        ]
        session = parse_report_lines(lines, "https://jazzdiscography.com/Artists/Test/test-disc.php")[0]
        self.assertIn("Ted Curson (t) on a-b.", session["notes"])
        self.assertNotIn("performance_notes", session["tracks"][-1])

    def test_repeated_title_candidates_are_not_silently_resolved(self):
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(Path("data/schema.sql").read_text())
        db.execute("INSERT INTO person(id,canonical_name) VALUES('p1','Bill Barron')")
        for recording_id in ("r1", "r2"):
            db.execute("INSERT INTO recording(id,canonical_title) VALUES(?,?)", (recording_id, "Blast Off"))
            db.execute(
                "INSERT INTO recording_credit(id,recording_id,person_id,credit_type) VALUES(?,?,?,'performer')",
                (f"c-{recording_id}", recording_id, "p1"),
            )
        matches = candidate_recording_matches(db, "Blast Off", "1961", {"bill barron"})
        self.assertEqual(len(matches), 2)
        db.close()


    def test_intro_metadata_captures_compiler_and_sources(self):
        metadata = parse_intro_metadata([
            "Compiled by Jeffrey Lovell",
            "Edited by Michael Fitzgerald",
            "First published - January 2006",
            "Primary Sources: Tom Lord Discography, Blue Note Discography",
            "Online Sources: Montreux Sounds website",
            "Sources:",
            "General discographies: Bruyninckx, Jepsen, Lord, Raben",
            "Discography Links",
        ], "https://jazzdiscography.com/Artists/Henderson/index.php")
        self.assertEqual(metadata["compiler"], "Jeffrey Lovell")
        self.assertEqual(metadata["editor"], "Michael Fitzgerald")
        self.assertIn("Lord", metadata["primarySources"])
        self.assertEqual(len(metadata["bibliography"]), 1)

    def test_report_page_intro_link_is_resolved_only_within_allowlist(self):
        document = "<a href=index.php>Return to the Joe Henderson intro page</a>"
        self.assertEqual(intro_url_from_html(document, "https://jazzdiscography.com/Artists/Henderson/JoeHenderson.php"),
                         "https://jazzdiscography.com/Artists/Henderson/index.php")
        external = "<a href=https://example.org/intro>Return to intro page</a>"
        self.assertIsNone(intro_url_from_html(external, "https://jazzdiscography.com/report.php"))
if __name__ == "__main__":
    unittest.main()
