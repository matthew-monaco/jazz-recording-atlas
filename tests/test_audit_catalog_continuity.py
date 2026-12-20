"""Tests for the pre-publication continuity audit."""
import unittest

from scripts.audit_catalog_continuity import audit_continuity, lost_paths


class CatalogContinuityAuditTests(unittest.TestCase):
    def test_allows_additions_and_nonempty_refreshes(self):
        prior = [{"id": "r1", "title": "Old", "credits": [{"name": "Piano"}], "spotify": {"trackId": "abc"}}]
        current = [{"id": "r1", "title": "New", "credits": [{"name": "Piano"}, {"name": "Bass"}], "spotify": {"trackId": "abc", "status": "matched"}, "genres": ["Jazz"]}]
        self.assertEqual(audit_continuity(prior, current), [])

    def test_detects_recording_and_nested_metadata_loss(self):
        prior = [{"id": "r1", "title": "Old", "credits": [{"name": "Piano"}], "spotify": {"trackId": "abc"}}]
        self.assertTrue(any("disappeared" in error for error in audit_continuity(prior, [])))
        current = [{"id": "r1", "title": "New", "credits": [], "spotify": {"trackId": None}}]
        errors = audit_continuity(prior, current)
        self.assertTrue(any("credits" in error for error in errors))
        self.assertTrue(any("spotify.trackId" in error for error in errors))

    def test_explicit_duplicate_merge_is_the_only_allowed_record_removal(self):
        prior = [{"id": "survivor", "title": "Tune"}, {"id": "merged", "title": "Tune"}]
        current = [{"id": "survivor", "title": "Tune"}]
        self.assertEqual(audit_continuity(prior, current, {"merged"}), [])

    def test_nested_lists_must_be_retained(self):
        self.assertEqual(lost_paths([{"source": "JTD"}], [] , "sessionEvidence"), ["sessionEvidence"])


if __name__ == "__main__":
    unittest.main()
