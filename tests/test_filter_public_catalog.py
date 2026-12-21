import json
import tempfile
import unittest
from pathlib import Path

from scripts.filter_public_catalog import verified_records, write_verified_catalog
from scripts.split_site_catalog import encode_records, write_manifest


class TestPublicCatalogFilter(unittest.TestCase):
    def test_only_verified_records_survive(self):
        rows = [
            {"id": "v1", "reviewStatus": "verified"},
            {"id": "candidate", "reviewStatus": "candidate"},
            {"id": "review", "reviewStatus": "needs_review"},
            {"id": "missing"},
        ]
        self.assertEqual([row["id"] for row in verified_records(rows)], ["v1"])

    def test_empty_verified_set_is_not_publishable(self):
        with self.assertRaisesRegex(ValueError, "No verified recordings"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                shards = root / "shards"
                shards.mkdir()
                (shards / "recordings-000.json").write_bytes(encode_records([
                    {"id": "c1", "reviewStatus": "candidate"}
                ]))
                write_verified_catalog(shards, root / "data.ts")

    def test_public_shards_and_manifest_are_verified_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shards = root / "shards"
            shards.mkdir()
            (shards / "recordings-000.json").write_bytes(encode_records([
                {"id": "v1", "reviewStatus": "verified"},
                {"id": "c1", "reviewStatus": "candidate"},
                {"id": "v2", "reviewStatus": "verified"},
            ]))
            count, excluded = write_verified_catalog(shards, root / "data.ts")
            self.assertEqual((count, excluded), (2, 1))
            published = json.loads((shards / "recordings-000.json").read_text())
            self.assertEqual([row["id"] for row in published], ["v1", "v2"])
            self.assertIn("expectedRecordCount = 2", (root / "data.ts").read_text())


if __name__ == "__main__":
    unittest.main()
