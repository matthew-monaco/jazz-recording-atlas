"""Regression tests for size-bounded site catalogue sharding."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.split_site_catalog import load_shards, split_file, split_records


class SiteCatalogShardingTests(unittest.TestCase):
    def sample_records(self):
        return [
            {"id": f"recording-{index}", "title": "Blue Train " + ("x" * 70), "credits": []}
            for index in range(19)
        ]

    def test_split_preserves_every_record_and_order_within_size_limit(self):
        records = self.sample_records()
        shards = split_records(records, max_bytes=550)
        self.assertGreater(len(shards), 1)
        self.assertEqual([record for shard in shards for record in shard], records)
        for shard in shards:
            encoded = (json.dumps(shard, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            self.assertLessEqual(len(encoded), 550)

    def test_split_file_writes_shards_and_manifest_that_reassemble_exactly(self):
        records = self.sample_records()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "recordings.json"
            output_dir = root / "catalog-shards"
            manifest = root / "data.ts"
            source.write_text(json.dumps(records), encoding="utf-8")
            count, shard_count = split_file(source, output_dir, manifest, max_bytes=550)
            self.assertEqual(count, len(records))
            self.assertGreater(shard_count, 1)
            self.assertEqual(load_shards(output_dir), records)
            manifest_text = manifest.read_text(encoding="utf-8")
            self.assertIn("export function loadRecordings(): Promise<void>", manifest_text)
            self.assertIn("export const recordings: Recording[] = [];", manifest_text)
            self.assertNotIn("await loadRecordings()", manifest_text)
            self.assertIn('new URL("./catalog-shards/recordings-000.json"', manifest_text)
            self.assertNotIn("import shard0 from", manifest_text)
            self.assertIn("const expectedRecordCount = " + str(len(records)) + ";", manifest_text)
            self.assertEqual(len(list(output_dir.glob("recordings-*.json"))), shard_count)

    def test_single_oversized_record_fails_instead_of_truncating(self):
        with self.assertRaisesRegex(ValueError, "exceeds the shard size limit"):
            split_records([{"id": "huge", "payload": "x" * 1000}], max_bytes=200)


if __name__ == "__main__":
    unittest.main()
