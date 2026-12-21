"""Tests continuity-preserving merges between refreshed catalog exports and previously published entries."""

import unittest

from scripts.merge_catalog_exports import merge_catalogs, validate_batch_overlaps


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


    def test_exact_recording_overlap_is_enrichment_not_a_duplicate(self):
        basis = '{"release":"release-1","disc":1,"track":1}'
        old = [{"id": "recording-1", "fieldEvidence": [{"field": "identity_basis", "value": basis}],
                "spotify": {"status": "matched", "trackId": "A" * 22},
                "credits": [{"name": "Existing credit"}]}]
        fresh = [{"id": "recording-1", "fieldEvidence": [{"field": "identity_basis", "value": basis}],
                  "spotify": {"status": "matched", "trackId": "A" * 22},
                  "credits": [{"name": "New evidenced credit"}]}]
        self.assertEqual(validate_batch_overlaps(old, fresh), {"recording-1"})
        merged = merge_catalogs(old, fresh)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["spotify"]["status"], "matched")
        self.assertEqual(merged[0]["spotify"]["trackId"], "A" * 22)
        self.assertEqual({credit["name"] for credit in merged[0]["credits"]},
                         {"Existing credit", "New evidenced credit"})

    def test_rejects_same_recording_id_with_different_identity_basis(self):
        old = [{"id": "recording-1",
                "fieldEvidence": [{"field": "identity_basis", "value": "release-1:1:1"}],
                "spotify": {"status": "matched", "trackId": "A" * 22}}]
        fresh = [{"id": "recording-1",
                  "fieldEvidence": [{"field": "identity_basis", "value": "release-2:1:1"}],
                  "spotify": {"status": "matched", "trackId": "A" * 22}}]
        with self.assertRaisesRegex(ValueError, "identity basis"):
            validate_batch_overlaps(old, fresh)

    def test_rejects_spotify_id_reused_by_a_different_recording(self):
        old = [{"id": "recording-1",
                "fieldEvidence": [{"field": "identity_basis", "value": "release-1:1:1"}],
                "spotify": {"status": "matched", "trackId": "A" * 22}}]
        fresh = [{"id": "recording-2",
                  "fieldEvidence": [{"field": "identity_basis", "value": "release-2:1:1"}],
                  "spotify": {"status": "matched", "trackId": "A" * 22}}]
        with self.assertRaisesRegex(ValueError, "already assigned"):
            validate_batch_overlaps(old, fresh)

    def test_fresh_nonempty_values_win(self):
        result = merge_catalogs(
            [{"id": "a", "durationSeconds": 200}],
            [{"id": "a", "durationSeconds": 210}],
        )
        self.assertEqual(result[0]["durationSeconds"], 210)


if __name__ == "__main__":
    unittest.main()
