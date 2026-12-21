"""Tests matching researched Wikipedia album and track evidence to existing releases without asserting unverified facts."""

import json
import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_wikipedia_album_metadata import duration_to_ms, ingest_record, ensure_wikipedia_source


class WikipediaAlbumEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path("data/schema.sql").read_text(encoding="utf-8"))
        ensure_wikipedia_source(self.db)
        self.db.execute(
            "INSERT INTO release(id,title,release_date,label) VALUES(?,?,?,?)",
            ("rel-1", "Kind of Blue", "1959-08-17", "Columbia"),
        )
        self.db.execute(
            """INSERT INTO release_artist_credit
               (id,release_id,artist_mbid,credited_name,artist_type,source_status,display_order)
               VALUES(?,?,?,?,?,?,?)""",
            ("rac-1", "rel-1", "mbid-miles", "Miles Davis", "unknown", "candidate", 1),
        )
        self.db.execute(
            """INSERT INTO release_track
               (id,release_id,disc_number,track_number,position,track_title)
               VALUES(?,?,?,?,?,?)""",
            ("rt-1", "rel-1", 1, 1, "A1", "So What"),
        )

    def tearDown(self):
        self.db.close()

    def record(self):
        return {
            "page_title": "Kind of Blue",
            "page_id": 123,
            "revision_id": 456,
            "revision_timestamp": "2026-12-18T12:00:00Z",
            "retrieved_at": "2026-12-19T12:00:00+00:00",
            "source_url": "https://en.wikipedia.org/wiki/Kind_of_Blue",
            "album_fields": {
                "name": "Kind of Blue",
                "artist": "Miles Davis",
                "released": "August 17, 1959",
                "recorded": "March 2 and April 22, 1959",
                "studio": "Columbia 30th Street Studio",
                "label": "Columbia",
                "producer": "Irving Townsend",
                "recorded_by": "Fred Plaut",
                "genre": "Jazz",
            },
            "section_citations": {
                "Lead": ["{{cite book}}", "https://example.org/liner-notes"],
                "Track listing": ["https://example.org/tracklist-source"],
            },
            "tracks": [{
                "track_number": 1,
                "tracklist_index": 1,
                "tracklist_template": "track listing",
                "template_index": 5,
                "title": "So What",
                "length": "9:22",
                "writer": "Miles Davis",
                "music": "Miles Davis",
                "lyrics": None,
                "arranger": "Gil Evans",
            }],
        }

    def test_exact_album_and_track_match_create_only_candidate_assertions(self):
        result = ingest_record(self.db, self.record())
        self.assertEqual(result["matchStatus"], "candidate")
        self.assertEqual(result["releaseId"], "rel-1")
        self.assertEqual(result["candidateTrackCount"], 1)
        self.assertEqual(result["tracks"][0]["releaseTrackId"], "rt-1")

        fields = {
            row["field_name"]: row["asserted_value"]
            for row in self.db.execute("SELECT field_name,asserted_value FROM source_assertion")
        }
        self.assertEqual(fields["release_date_text"], "August 17, 1959")
        self.assertEqual(fields["album_recorded_period_text"], "March 2 and April 22, 1959")
        self.assertEqual(fields["album_studio_text"], "Columbia 30th Street Studio")
        self.assertEqual(fields["recorded_by_text"], "Fred Plaut")
        self.assertEqual(fields["duration_ms"], "562000")
        self.assertEqual(fields["composer_text"], "Miles Davis")
        self.assertEqual(fields["lyricist_text"] if "lyricist_text" in fields else None, None)
        self.assertNotIn("recording_date", fields)

        # Candidate evidence never changes the canonical release date. It may fill
        # a missing release-track duration, but never overwrites an existing one.
        self.assertEqual(self.db.execute("SELECT release_date FROM release WHERE id='rel-1'").fetchone()[0], "1959-08-17")
        self.assertEqual(self.db.execute("SELECT duration_ms FROM release_track WHERE id='rt-1'").fetchone()[0], 562000)
        self.assertTrue(all(row[0] == "candidate" for row in self.db.execute("SELECT assertion_status FROM source_assertion")))
        notes = json.loads(self.db.execute("SELECT notes FROM source_assertion LIMIT 1").fetchone()[0])
        self.assertEqual(notes["license"], "CC BY-SA 4.0")
        self.assertTrue(notes["citationsInSection"])

    def test_ambiguous_release_editions_are_not_linked(self):
        self.db.execute(
            "INSERT INTO release(id,title,release_date) VALUES(?,?,?)",
            ("rel-2", "Kind of Blue", "1959-09-01"),
        )
        self.db.execute(
            """INSERT INTO release_artist_credit
               (id,release_id,artist_mbid,credited_name,artist_type,source_status,display_order)
               VALUES(?,?,?,?,?,?,?)""",
            ("rac-2", "rel-2", "mbid-miles-2", "Miles Davis", "unknown", "candidate", 1),
        )
        result = ingest_record(self.db, self.record())
        self.assertEqual(result["matchStatus"], "needs_review")
        self.assertIsNone(result["releaseId"])
        self.assertEqual(result["candidateAlbumAssertions"], 0)

    def test_year_conflict_requires_review(self):
        record = self.record()
        record["album_fields"]["released"] = "August 17, 1960"
        result = ingest_record(self.db, record)
        self.assertEqual(result["matchStatus"], "needs_review")
        self.assertIsNone(result["releaseId"])

    def test_album_recording_period_is_not_recording_date(self):
        result = ingest_record(self.db, self.record())
        row = self.db.execute(
            "SELECT asserted_value FROM source_assertion WHERE field_name='album_recorded_period_text'"
        ).fetchone()
        self.assertEqual(row[0], "March 2 and April 22, 1959")
        self.assertEqual(result["matchStatus"], "candidate")

    def test_duration_parser_rejects_invalid_values(self):
        self.assertEqual(duration_to_ms("9:22"), 562000)
        self.assertEqual(duration_to_ms("1:02:03"), 3723000)
        self.assertIsNone(duration_to_ms("9:99"))
        self.assertIsNone(duration_to_ms("about nine minutes"))


    def test_multiple_tracklists_require_manual_edition_mapping(self):
        record = self.record()
        alternate = dict(record["tracks"][0])
        alternate["tracklist_index"] = 2
        alternate["tracklist_template"] = "track listing"
        alternate["template_index"] = 9
        alternate["title"] = "So What (alternate mix)"
        record["tracks"].append(alternate)
        result = ingest_record(self.db, record)
        self.assertEqual(result["matchStatus"], "candidate")
        self.assertEqual(result["candidateTrackCount"], 0)
        self.assertTrue(all(item["matchStatus"] == "needs_review" for item in result["tracks"]))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM source_assertion WHERE entity_type='release_track'").fetchone()[0], 0)
if __name__ == "__main__":
    unittest.main()
