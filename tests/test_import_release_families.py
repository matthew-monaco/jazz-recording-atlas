"""Tests for explicit, evidence-backed original/reissue family ingestion."""
import sqlite3
import unittest
from pathlib import Path

from scripts.import_release_families import import_release_families, validate_family

ROOT = Path(__file__).resolve().parents[1]


class ReleaseFamilyImportTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        self.db.executemany(
            "INSERT INTO release(id,title,release_date) VALUES(?,?,?)",
            [("original", "Kind of Blue", "1959"), ("expanded", "Kind of Blue Expanded", "1998")],
        )
        self.db.execute(
            "INSERT INTO source(id,name,source_type) VALUES(?,?,?)",
            ("label-notes", "Label release notes", "publication"),
        )

    def tearDown(self):
        self.db.close()

    def manifest(self):
        return {"families": [{
            "id": "kind-of-blue-family",
            "title": "Kind of Blue",
            "original_release_id": "original",
            "review_status": "verified",
            "original_tracklist_status": "verified",
            "members": [
                {"release_id": "original", "edition_type": "original", "review_status": "verified", "tracklist_status": "verified",
                 "source_id": "label-notes", "source_url": "https://example.test/original",
                 "source_locator": "Original LP tracklist"},
                {"release_id": "expanded", "edition_type": "expanded", "review_status": "verified", "tracklist_status": "verified",
                 "source_id": "label-notes", "source_url": "https://example.test/expanded",
                 "source_locator": "Expanded CD tracklist"},
            ],
        }]}

    def test_imports_verified_family_and_members_idempotently(self):
        payload = self.manifest()
        self.assertEqual(import_release_families(self.db, payload), (1, 2))
        self.assertEqual(import_release_families(self.db, payload), (1, 2))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_family").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_family_member").fetchone()[0], 2)

    def test_verified_membership_requires_source_url_and_locator(self):
        family = self.manifest()["families"][0]
        family["members"][1].pop("source_locator")
        with self.assertRaisesRegex(ValueError, "requires source_id"):
            validate_family(family)

    def test_verified_family_requires_verified_original_tracklist(self):
        family = self.manifest()["families"][0]
        family["original_tracklist_status"] = "candidate"
        with self.assertRaisesRegex(ValueError, "original_tracklist_status"):
            validate_family(family)

    def test_original_release_must_be_an_explicit_original_member(self):
        family = self.manifest()["families"][0]
        family["members"][0]["edition_type"] = "reissue"
        with self.assertRaisesRegex(ValueError, "exact original_release_id"):
            validate_family(family)

    def test_unknown_release_is_rejected_without_partial_write(self):
        family = self.manifest()["families"][0]
        family["members"][1]["release_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "unknown member release_id"):
            import_release_families(self.db, {"families": [family]})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_family").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
