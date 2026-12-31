import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import stage_scoped_discogs_dump as stage


class ScopedDiscogsStageTests(unittest.TestCase):
    def test_stage_reads_only_approved_file_and_writes_separate_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_dir = root / "discogs-dumps" / "2026-12-01"
            source_dir.mkdir(parents=True)
            source = source_dir / "discogs_20261201_releases.xml.gz"
            output = root / "atlas-derived" / "discogs-2026-12-01" / "jazz-releases.jsonl"
            master_jsonl = output.parent / "jazz-masters.jsonl"
            master_jsonl.parent.mkdir(parents=True)
            master_jsonl.write_text(json.dumps({"discogs_master_id": "456"}) + "\n", encoding="utf-8")
            xml = b"""<?xml version="1.0" encoding="UTF-8"?>
            <releases>
              <release id="123" master_id="456">
                <title>Test Jazz Album</title><year>1960</year>
                <genres><genre>Jazz</genre></genres>
                <artists><artist><id>1</id><name>Test Artist</name></artist></artists>
                <tracklist><track><position>A1</position><title>Test Tune</title><duration>3:12</duration></track></tracklist>
              </release>
              <release id="124" master_id="456"><title>Edition without Jazz tags</title><genres><genre>Rock</genre></genres></release>
              <release id="125"><title>Not in a Jazz master</title><genres><genre>Rock</genre></genres></release>
            </releases>"""
            with gzip.open(source, "wb") as stream:
                stream.write(xml)

            with patch.multiple(
                stage,
                SOURCE_DIR=source_dir,
                SOURCE_FILE=source,
                DERIVED_ROOT=output.parent.parent,
                OUTPUT_DIR=output.parent,
                OUTPUT_FILE=output,
                MASTER_JSONL=master_jsonl,
                SUMMARY_FILE=output.parent / "stage-summary.json",
            ):
                result = stage.stage(source, output)

            self.assertEqual(result["jazz_releases_written"], 2)
            self.assertFalse(result["source_modified"])
            self.assertEqual(result["folders_enumerated"], 0)
            self.assertTrue(output.is_file())
            records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
            record = records[0]
            self.assertEqual(record["discogs_release_id"], "123")
            self.assertEqual([item["discogs_release_id"] for item in records], ["123", "124"])
            self.assertEqual(record["tracks"][0]["title"], "Test Tune")
            self.assertTrue((output.parent / "stage-summary.json").is_file())
            self.assertTrue(source.is_file())

    def test_refuses_a_file_outside_the_allow_list(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_dir = root / "approved"
            source_dir.mkdir()
            approved = source_dir / "discogs_20261201_releases.xml.gz"
            approved.write_bytes(b"")
            other = root / "other.xml.gz"
            other.write_bytes(b"")
            with patch.multiple(stage, SOURCE_DIR=source_dir, SOURCE_FILE=approved):
                with self.assertRaisesRegex(ValueError, "outside the approved"):
                    stage.validate_paths(other, root / "derived" / "out.jsonl")

    def test_refuses_output_inside_source_dump_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_dir = root / "approved"
            source_dir.mkdir()
            source = source_dir / "discogs_20261201_releases.xml.gz"
            source.write_bytes(b"complete")
            with patch.multiple(stage, SOURCE_DIR=source_dir, SOURCE_FILE=source):
                with self.assertRaisesRegex(ValueError, "separate from the source"):
                    stage.validate_paths(source, source_dir / "derived.jsonl")


if __name__ == "__main__":
    unittest.main()
