import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import stage_scoped_discogs_masters as stage


class ScopedDiscogsMastersStageTests(unittest.TestCase):
    def test_stages_only_the_approved_masters_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_dir = root / "discogs-dumps" / "2026-12-01"
            source_dir.mkdir(parents=True)
            source = source_dir / "discogs_20261201_masters.xml.gz"
            output = root / "atlas-derived" / "discogs-2026-12-01" / "jazz-masters.jsonl"
            xml = b"""<masters>
              <master id="77"><main_release>1001</main_release><title>Kind of Blue</title>
                <year>1959</year><genres><genre>Jazz</genre></genres></master>
              <master id="78"><title>Rock Album</title><genres><genre>Rock</genre></genres></master>
            </masters>"""
            with gzip.open(source, "wb") as stream:
                stream.write(xml)

            with patch.multiple(
                stage,
                SOURCE_DIR=source_dir,
                SOURCE_FILE=source,
                DERIVED_ROOT=output.parent.parent,
                OUTPUT_DIR=output.parent,
                OUTPUT_FILE=output,
                SUMMARY_FILE=output.parent / "masters-stage-summary.json",
            ):
                result = stage.stage(source, output)

            self.assertEqual(result["jazz_masters_written"], 1)
            self.assertFalse(result["source_modified"])
            record = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(record["discogs_master_id"], "77")
            self.assertEqual(record["main_release_discogs_id"], "1001")
            self.assertTrue(source.is_file())

    def test_refuses_masters_file_outside_approved_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_dir = root / "approved"
            source_dir.mkdir()
            approved = source_dir / "discogs_20261201_masters.xml.gz"
            approved.write_bytes(b"")
            other = root / "other.xml.gz"
            other.write_bytes(b"")
            with patch.multiple(stage, SOURCE_DIR=source_dir, SOURCE_FILE=approved):
                with self.assertRaisesRegex(ValueError, "outside the approved"):
                    stage.validate_paths(other, root / "derived" / "out.jsonl")


if __name__ == "__main__":
    unittest.main()
