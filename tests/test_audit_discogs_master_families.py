import sqlite3
import unittest
from pathlib import Path

from scripts.audit_discogs_master_families import build_report


class DiscogsMasterFamilyAuditTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        self.db.executescript(schema.read_text(encoding="utf-8"))
        self.db.execute(
            "INSERT INTO source(id,name,source_type,url) VALUES('discogs-data-dump','Discogs dump','discography','https://www.discogs.com/')"
        )

    def tearDown(self):
        self.db.close()

    def add_release(self, release_id, discogs_id, master_id, date, titles):
        self.db.execute(
            """INSERT INTO release(id,title,release_date,release_date_precision,discogs_release_id)
               VALUES(?,?,?,'year',?)""",
            (release_id, "Kind of Blue", date, discogs_id),
        )
        self.db.execute(
            """INSERT INTO release_source_identifier
               (id,release_id,source_id,namespace,external_id,source_url,source_locator)
               VALUES(?,?,?,?,?,?,?)""",
            (f"xid-{release_id}", release_id, "discogs-data-dump", "discogs-master",
             master_id, f"https://www.discogs.com/master/{master_id}",
             f"Discogs release {discogs_id} master_id"),
        )
        self.db.execute(
            """INSERT INTO external_identifier
               (id,entity_type,entity_id,namespace,external_id,source_id)
               VALUES(?, 'release', ?, 'discogs-release', ?, 'discogs-data-dump')""",
            (f"release-xid-{release_id}", release_id, discogs_id),
        )
        for index, title in enumerate(titles, start=1):
            self.db.execute(
                """INSERT INTO release_track
                   (id,release_id,disc_number,track_number,position,track_title)
                   VALUES(?,?,1,?,?,?)""",
                (f"{release_id}-t{index}", release_id, index, f"A{index}", title),
            )

    def test_shared_master_groups_editions_without_verifying_family(self):
        self.add_release("r1", "1001", "77", "1959", ["So What", "Freddie Freeloader"])
        self.add_release("r2", "1002", "77", "1960", ["So What", "Freddie Freeloader"])
        self.add_release("r3", "1003", "88", "1961", ["Different Album"])
        report = build_report(self.db)
        self.assertEqual(report["master_ids_examined"], 2)
        self.assertEqual(report["candidate_family_count"], 1)
        family = report["release_family_candidates"][0]
        self.assertEqual(family["discogs_master_id"], "77")
        self.assertEqual(family["candidate_status"], "review_required")
        self.assertFalse(family["automatic_family_creation"])
        self.assertEqual(family["possible_earliest_release_id"], "r1")
        self.assertTrue(family["pairwise_tracklist_evidence"][0]["tracklist"]["is_exact_ordered_tracklist"])
        self.assertEqual(
            [release["discogs_release_id"] for release in family["releases"]],
            ["1001", "1002"],
        )

    def test_discogs_main_release_pointer_is_reported_as_unverified_claim(self):
        self.add_release("r1", "1001", "77", "1959", ["So What"])
        self.add_release("r2", "1002", "77", "1960", ["So What"])
        self.db.execute(
            """INSERT INTO discogs_master_source_record
               (id,master_id,main_release_discogs_id,title,year,artists_json,genres_json,
                styles_json,source_id,source_url,source_locator)
               VALUES('master-77','77','1002','Kind of Blue','1959','[]','[\\"Jazz\\"]',
                      '[\\"Modal\\"]','discogs-data-dump',
                      'https://www.discogs.com/master/77','Master 77; dump 2026-12-01')"""
        )
        family = build_report(self.db)["release_family_candidates"][0]
        self.assertEqual(family["discogs_main_release_claims"], ["1002"])
        self.assertEqual(family["mapped_discogs_main_release_candidate_ids"], ["r2"])
        self.assertIn("not automatically verified", family["main_release_note"])
        self.assertEqual(family["discogs_master_source_records"][0]["genres"], ["Jazz"])

    def test_missing_source_identifier_table_fails_clearly(self):
        db = sqlite3.connect(":memory:")
        with self.assertRaisesRegex(ValueError, "release_source_identifier table is missing"):
            build_report(db)
        db.close()


if __name__ == "__main__":
    unittest.main()
