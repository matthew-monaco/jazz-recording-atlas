import unittest

from scripts.missing_metadata import SearchBudget, build_gap_queue


class MissingMetadataQueueTests(unittest.TestCase):
    def record(self, **overrides):
        value = {
            "id": "r1", "title": "Example", "provenance": ["MusicBrainz Core"],
            "durationSeconds": 180,
            "recordingDate": {"value": None},
            "credits": [],
            "works": [{"title": "Example", "credits": [
                {"name": "Composer", "role": "composer", "sourceStatus": "verified"}
            ]}],
            "fieldEvidence": [],
            "wikipediaEvidence": [],
        }
        value.update(overrides)
        return value

    def test_missing_required_composer_and_duration_are_queued(self):
        queue = build_gap_queue([self.record(durationSeconds=None, works=[])])
        track = queue["tracks"][0]
        self.assertEqual(track["status"], "incomplete")
        self.assertEqual(track["requiredMissingOrUnverified"], ["duration", "composer"])
        self.assertTrue({"duration", "composer"} <= {f["field"] for f in track["fields"]})

    def test_instrumental_does_not_queue_lyricist(self):
        queue = build_gap_queue([self.record()])
        self.assertNotIn("lyricist", {f["field"] for f in queue["tracks"][0]["fields"]})

    def test_explicit_lyricist_applicability_queues_lyricist(self):
        queue = build_gap_queue([self.record(lyricistExpected=True)])
        self.assertIn("lyricist", {f["field"] for f in queue["tracks"][0]["fields"]})

    def test_missing_personnel_is_optional_partial_not_incomplete(self):
        queue = build_gap_queue([self.record()])
        track = queue["tracks"][0]
        self.assertEqual(track["status"], "partial")
        self.assertEqual(track["requiredMissingOrUnverified"], [])
        self.assertIn("personnel", track["optionalMissingOrUnverified"])

    def test_prior_timeout_is_preserved_and_field_remains_queued(self):
        previous = {"tracks": [{"recordingId": "r1", "attempts": [
            {"field": "personnel", "sourceId": "wikipedia-article-sections", "outcome": "timeout"}
        ]}]}
        queue = build_gap_queue([self.record()], previous)
        field = next(f for f in queue["tracks"][0]["fields"] if f["field"] == "personnel")
        self.assertEqual(field["state"], "timed_out")
        self.assertTrue(field["attempts"])
        self.assertNotIn("wikipedia-article-sections", [s["sourceId"] for s in field["nextSources"]])

    def test_search_budget_obeys_field_and_track_deadlines(self):
        now = [100.0]
        budget = SearchBudget(track_seconds=20, field_seconds=8, clock=lambda: now[0])
        self.assertEqual(budget.start_field(), 8)
        now[0] += 7
        self.assertTrue(budget.can_start_request())
        now[0] += 2
        self.assertFalse(budget.can_start_request())
        budget.start_field()
        now[0] += 11
        self.assertEqual(budget.remaining_seconds(), 0)


if __name__ == "__main__":
    unittest.main()
