import json
import unittest
from pathlib import Path

from scripts.export_rebuild_catalog import validate_report
from scripts.validate_rebuild_album import validate


ROOT = Path(__file__).resolve().parents[1]


class PilotPublicationReadinessTests(unittest.TestCase):
    def test_existing_complete_pilots_pass_the_final_publication_contract(self):
        for album_id in ("kind-of-blue", "time-out", "blue-train"):
            with self.subTest(album=album_id):
                report = json.loads((ROOT / "data/rebuild/research" / f"{album_id}.json").read_text(encoding="utf-8"))
                self.assertEqual(validate(report), [])
                self.assertEqual(validate_report(report), [])


if __name__ == "__main__":
    unittest.main()
