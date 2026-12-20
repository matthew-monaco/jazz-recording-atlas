#!/usr/bin/env python3
"""Build an actionable review queue from session-level specialist-discography evidence."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def audit(db: sqlite3.Connection) -> dict:
    db.row_factory = sqlite3.Row
    counts = {
        "sessions": db.execute("SELECT COUNT(*) FROM recording_session").fetchone()[0],
        "sessionTracks": db.execute("SELECT COUNT(*) FROM recording_session_track").fetchone()[0],
        "candidateLinks": db.execute(
            "SELECT COUNT(*) FROM recording_session_track WHERE match_status='candidate'"
        ).fetchone()[0],
        "needsReview": db.execute(
            "SELECT COUNT(*) FROM recording_session_track WHERE match_status='needs_review'"
        ).fetchone()[0],
        "unmatched": db.execute(
            "SELECT COUNT(*) FROM recording_session_track WHERE match_status='unmatched'"
        ).fetchone()[0],
    }
    field_evidence = {
        "sessionDate": db.execute(
            "SELECT COUNT(*) FROM recording_session WHERE session_date IS NOT NULL"
        ).fetchone()[0],
        "location": db.execute(
            "SELECT COUNT(*) FROM recording_session WHERE location IS NOT NULL"
        ).fetchone()[0],
        "sessionPersonnelRoster": db.execute(
            "SELECT COUNT(*) FROM recording_session WHERE personnel_raw IS NOT NULL"
        ).fetchone()[0],
        "trackDuration": db.execute(
            "SELECT COUNT(*) FROM recording_session_track WHERE source_duration_ms IS NOT NULL"
        ).fetchone()[0],
        "trackComposer": db.execute(
            "SELECT COUNT(*) FROM recording_session_track WHERE composer_text IS NOT NULL"
        ).fetchone()[0],
        "performanceNotes": db.execute(
            "SELECT COUNT(*) FROM recording_session_track WHERE performance_notes IS NOT NULL AND performance_notes!='[]'"
        ).fetchone()[0],
    }
    rows = db.execute(
        """SELECT rst.id AS session_track_id,rst.recording_id,r.canonical_title,
                  r.recording_date,rs.session_date,rs.session_date_precision,
                  rs.location,rs.label,rs.leader,rs.personnel_raw,
                  rs.notes_raw,rs.report_metadata,rs.confidence,rs.review_status AS session_status,
                  rs.source_url,rs.source_locator,src.name AS source_name,
                  rst.source_track_title,rst.track_position,rst.source_locator AS track_locator,
                  rst.source_duration_ms,rst.composer_text,rst.performance_notes,rst.matrix_text,rst.issue_text,
                  rst.match_status,rst.match_rationale
           FROM recording_session_track rst
           JOIN recording_session rs ON rs.id=rst.session_id
           JOIN source src ON src.id=rs.source_id
           LEFT JOIN recording r ON r.id=rst.recording_id
           ORDER BY CASE rst.match_status WHEN 'candidate' THEN 0 WHEN 'needs_review' THEN 1 ELSE 2 END,
                    rs.session_date,rs.leader,rst.source_track_title"""
    ).fetchall()
    queue = []
    for row in rows:
        queue.append({
            "sessionTrackId": row["session_track_id"],
            "recordingId": row["recording_id"],
            "recordingTitle": row["canonical_title"],
            "currentRecordingDate": row["recording_date"],
            "sourceTrackTitle": row["source_track_title"],
            "trackPosition": row["track_position"],
            "sessionDate": row["session_date"],
            "sessionDatePrecision": row["session_date_precision"],
            "location": row["location"],
            "label": row["label"],
            "leader": row["leader"],
            "sessionPersonnelRoster": row["personnel_raw"],
            "sessionNotes": json.loads(row["notes_raw"] or "[]"),
            "sourceDurationMs": row["source_duration_ms"],
            "matrixText": row["matrix_text"],
            "issueReferences": json.loads(row["issue_text"] or "[]"),
            "composerText": row["composer_text"],
            "performanceNotes": json.loads(row["performance_notes"] or "[]"),
            "reportMetadata": json.loads(row["report_metadata"] or "{}"),
            "source": row["source_name"],
            "sourceUrl": row["source_url"],
            "sourceLocator": row["source_locator"],
            "trackLocator": row["track_locator"],
            "confidence": row["confidence"],
            "sessionStatus": row["session_status"],
            "matchStatus": row["match_status"],
            "matchRationale": row["match_rationale"],
        })
    return {
        "sessions": counts["sessions"],
        "sessionTracks": counts["sessionTracks"],
        "matchCounts": {
            "candidate": counts["candidateLinks"],
            "needsReview": counts["needsReview"],
            "unmatched": counts["unmatched"],
        },
        "sessionEvidenceCounts": field_evidence,
        "reviewQueue": queue,
        "policy": [
            "This report contains candidate source evidence, not accepted canonical metadata.",
            "Session personnel rosters are session-scoped and must not be copied to every track.",
            "A candidate link requires exact normalized title plus overlap with an existing credited performer and no known date-year conflict.",
            "Ambiguous and unmatched tracks remain visible for manual review; no duplicate performances are merged.",
            "Source unavailability or parser failure is not evidence that a field is absent.",
            "Release-edition dates and durations must not be substituted for recording-session dates or canonical recording duration.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(ROOT / "data" / "atlas.sqlite3"))
    parser.add_argument("--output", default="session-evidence-review.json")
    args = parser.parse_args()
    with sqlite3.connect(args.db) as db:
        report = audit(db)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Session evidence: {report['sessions']} sessions, {report['sessionTracks']} tracks, "
        f"{report['matchCounts']['candidate']} candidate links, "
        f"{report['matchCounts']['needsReview']} needs review, "
        f"{report['matchCounts']['unmatched']} unmatched."
    )


if __name__ == "__main__":
    main()
