"""Tests continuity-preserving merges between refreshed catalog exports and previously published entries."""

import unittest

from scripts.merge_catalog_exports import merge_catalogs


class MergeCatalogExportsTests(unittest.TestCase):
    def test_preserves_old_recordings_and_merges_missing_fields(self):
        old = [
            {"id": "a", "title": "A", "credits": [{"name": "Old sideman"}],
             "provenance": ["Legacy source"]},
            {"id": "b", "title": "B"},
        ]
        current = [
            {"id": "a", "title": "A refreshed", "credits": [],
             "provenance": ["MusicBrainz"]},
            {"id": "c", "title": "C"},
        ]
        result = merge_catalogs(old, current)
        self.assertEqual({item["id"] for item in result}, {"a", "b", "c"})
        refreshed = next(item for item in result if item["id"] == "a")
        self.assertEqual(refreshed["title"], "A refreshed")
        self.assertEqual(refreshed["credits"], [{"name": "Old sideman"}])
        self.assertEqual(set(refreshed["provenance"]), {"Legacy source", "MusicBrainz"})

    def test_does_not_reintroduce_recordings_removed_by_duplicate_merge(self):
        old = [{"id": "survivor", "title": "Tune"}, {"id": "merged-away", "title": "Tune"}]
        current = [{"id": "survivor", "title": "Tune refreshed"}]
        result = merge_catalogs(old, current, {"merged-away"})
        self.assertEqual([item["id"] for item in result], ["survivor"])

    def test_fresh_nonempty_values_win(self):
        result = merge_catalogs(
            [{"id": "a", "durationSeconds": 200}],
            [{"id": "a", "durationSeconds": 210}],
        )
        self.assertEqual(result[0]["durationSeconds"], 210)


if __name__ == "__main__":
    unittest.main()
