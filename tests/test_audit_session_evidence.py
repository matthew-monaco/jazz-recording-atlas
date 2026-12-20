"""Tests conversion of specialist session evidence into an actionable, reviewable queue."""

import sqlite3
import unittest

from scripts.audit_session_evidence import audit
from pathlib import Path


class SessionEvidenceAuditTests(unittest.TestCase):
    def test_audit_reports_candidate_and_unmatched_evidence_without_promoting_it(self):
        db = sqlite3.connect(":memory:")
        db.executescript(Path("data/schema.sql").read_text())
        db.execute("INSERT INTO source(id,name,source_type) VALUES('brian','BRIAN','discography')")
        db.execute("INSERT INTO recording(id,canonical_title,review_status) VALUES('r1','Blast Off','candidate')")
        db.execute(
            """INSERT INTO recording_session
            (id,source_id,source_url,source_locator,leader,session_date,
             session_date_precision,location,personnel_raw,confidence)
            VALUES('s1','brian','https://jazzdiscography.com/report','session-1',
                   'Bill Barron','1961-02-21','day','Newark, NJ',
                   'Bill Barron (ts), Ted Curson (t)','medium')"""
        )
        db.execute(
            """INSERT INTO recording_session_track
            (id,session_id,recording_id,source_track_title,track_position,
             source_duration_ms,match_status,match_rationale,matrix_text,issue_text)
            VALUES('st1','s1','r1','Blast Off','a',576000,'candidate','Exact title and performer overlap','tk 01','["Savoy LP MG 12160"]')"""
        )
        db.execute(
            """INSERT INTO recording_session_track
            (id,session_id,source_track_title,track_position,match_status,match_rationale)
            VALUES('st2','s1','Unknown Tune','b','unmatched','No exact title and performer overlap')"""
        )
        report = audit(db)
        self.assertEqual(report["sessions"], 1)
        self.assertEqual(report["sessionTracks"], 2)
        self.assertEqual(report["matchCounts"]["candidate"], 1)
        self.assertEqual(report["matchCounts"]["unmatched"], 1)
        self.assertEqual(report["sessionEvidenceCounts"]["location"], 1)
        self.assertEqual(report["reviewQueue"][0]["recordingTitle"], "Blast Off")
        self.assertEqual(report["reviewQueue"][0]["sessionPersonnelRoster"], "Bill Barron (ts), Ted Curson (t)")
        self.assertEqual(report["reviewQueue"][0]["matrixText"], "tk 01")
        self.assertEqual(report["reviewQueue"][0]["issueReferences"], ["Savoy LP MG 12160"])
        self.assertIn("candidate source evidence", " ".join(report["policy"]))
        db.close()


if __name__ == "__main__":
    unittest.main()
