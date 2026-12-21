import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CYCLE = ROOT / "data" / "research-cycles" / "cycle-001.json"


class TestAdaptiveResearchCycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(CYCLE.read_text(encoding="utf-8"))

    def test_cycle_has_exactly_ten_unique_albums(self):
        albums = self.data["albums"]
        keys = [(row["artist"].casefold(), row["album"].casefold()) for row in albums]
        self.assertEqual(len(albums), 10)
        self.assertEqual(len(set(keys)), 10)
        self.assertEqual(len(self.data["research_log"]), 10)

    def test_every_album_has_a_research_record_and_canonical_track_count(self):
        research = {
            (row["artist"].casefold(), row["album"].casefold()): row
            for row in self.data["research_log"]
        }
        total = 0
        for album in self.data["albums"]:
            key = (album["artist"].casefold(), album["album"].casefold())
            self.assertIn(key, research)
            record = research[key]
            self.assertGreater(record["original_programme_track_count"], 0)
            self.assertGreater(record["original_release_year"], 0)
            total += record["original_programme_track_count"]
        self.assertEqual(total, 102)
        self.assertEqual(self.data["original_programme_total_tracks"], 102)

    def test_cycle_is_not_marked_complete_or_published(self):
        self.assertEqual(self.data["status"], "research_in_progress")
        self.assertTrue(all(row["cycle_status"] == "research_in_progress" for row in self.data["albums"]))


if __name__ == "__main__":
    unittest.main()
