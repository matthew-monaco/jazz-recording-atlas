import io
import json
import sqlite3
import unittest
from pathlib import Path

from scripts.ingest_discogs_masters import import_master_records, iter_master_jsonl


class DiscogsMasterImportTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        self.db.executescript(schema.read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def record(self):
        return {
            "discogs_master_id": "77",
            "main_release_discogs_id": "1001",
            "title": "Kind of Blue",
            "year": "1959",
            "artists": [{"discogs_artist_id": "1", "name": "Miles Davis"}],
            "genres": ["Jazz"],
            "styles": ["Modal"],
            "source_url": "https://www.discogs.com/master/77",
        }

    def test_import_is_idempotent_per_snapshot_and_preserves_new_snapshots(self):
        record = self.record()
        self.assertEqual(import_master_records(self.db, iter([record]), "2026-12-01"), 1)
        self.assertEqual(import_master_records(self.db, iter([record]), "2026-12-01"), 0)
        revised = dict(record, main_release_discogs_id="1002")
        self.assertEqual(import_master_records(self.db, iter([revised]), "2027-01-01"), 1)
        rows = self.db.execute(
            """SELECT main_release_discogs_id,source_locator FROM discogs_master_source_record
               WHERE master_id='77' ORDER BY source_locator"""
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row[0] for row in rows}, {"1001", "1002"})

    def test_jsonl_reader_rejects_invalid_and_incomplete_records(self):
        with self.assertRaisesRegex(ValueError, "invalid Discogs Master JSONL"):
            list(iter_master_jsonl(io.BytesIO(b"{bad json}\n")))
        with self.assertRaisesRegex(ValueError, "lacks a master ID"):
            list(iter_master_jsonl(io.BytesIO(b'{"title":"Missing ID"}\n')))


if __name__ == "__main__":
    unittest.main()
