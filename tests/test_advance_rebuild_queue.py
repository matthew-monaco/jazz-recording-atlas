import unittest

from scripts.advance_rebuild_queue import advance_queue


def album(album_id):
    return {
        "id": album_id,
        "musicbrainz_release_group_id": f"rg-{album_id}",
        "musicbrainz_release_id": f"release-{album_id}",
        "expected_original_tracks": 1,
    }


class AdvanceRebuildQueueTests(unittest.TestCase):
    def setUp(self):
        self.queue = {"albums": [album("current"), album("retry"), album("priority")]}

    def test_failed_album_retries_precede_priority_queue(self):
        state = {
            "completed": [],
            "next_album_index": 0,
            "retry_queue": ["retry"],
            "priority_queue": ["priority"],
        }
        updated, dispatch = advance_queue(self.queue, state, "current")
        self.assertEqual(dispatch["album_id"], "retry")
        self.assertEqual(updated["priority_queue"], ["priority"])

    def test_priority_queue_runs_before_catalogue_index(self):
        state = {
            "completed": [],
            "next_album_index": 0,
            "retry_queue": [],
            "priority_queue": ["priority"],
        }
        updated, dispatch = advance_queue(self.queue, state, "current")
        self.assertEqual(dispatch["album_id"], "priority")
        self.assertEqual(updated["priority_queue"], ["priority"])

    def test_completed_priority_items_are_removed(self):
        state = {
            "completed": ["priority"],
            "next_album_index": 2,
            "retry_queue": [],
            "priority_queue": ["priority"],
        }
        updated, dispatch = advance_queue(self.queue, state, "current")
        self.assertEqual(updated["priority_queue"], [])
        self.assertIsNone(dispatch)


if __name__ == "__main__":
    unittest.main()
