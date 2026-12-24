import unittest

from scripts.pause_failed_rebuild_album import pause_failed_album


class PauseFailedRebuildAlbumTests(unittest.TestCase):
    def test_failed_album_is_preserved_at_front_and_queue_is_paused(self):
        queue = {"albums":[{"id":"mingus-ah-um"},{"id":"the-sidewinder"},{"id":"a-love-supreme"},{"id":"waltz-for-debby"}]}
        state = {
            "completed":["kind-of-blue","mingus-ah-um"],
            "failed":["waltz-for-debby"],
            "retry_queue":["the-sidewinder","a-love-supreme"],
            "next_album_index":10,
            "queue_paused":False,
            "consecutive_failures":0,
        }
        updated, dispatch = pause_failed_album(queue,state,"mingus-ah-um",12345)
        self.assertTrue(updated["queue_paused"])
        self.assertEqual(updated["retry_queue"],["mingus-ah-um","the-sidewinder","a-love-supreme"])
        self.assertNotIn("mingus-ah-um",updated["completed"])
        self.assertIn("mingus-ah-um",updated["failed"])
        self.assertEqual(updated["next_album_index"],10)
        self.assertEqual(updated["consecutive_failures"],1)
        self.assertEqual(dispatch["album_id"],"")
        self.assertFalse(dispatch["auto_advance"])

    def test_late_duplicate_failure_does_not_undo_completed_album_or_next_dispatch(self):
        queue={"albums":[{"id":"the-sidewinder"},{"id":"a-love-supreme"}]}
        state={"completed":["the-sidewinder"],"failed":["the-sidewinder"],
               "retry_queue":["a-love-supreme"],"queue_paused":False,
               "consecutive_failures":0}
        current_dispatch={"album_id":"a-love-supreme","publish_to_site":True,"auto_advance":True}
        updated,dispatch=pause_failed_album(
            queue,state,"the-sidewinder",99999,"publication",current_dispatch)
        self.assertIn("the-sidewinder",updated["completed"])
        self.assertNotIn("the-sidewinder",updated["failed"])
        self.assertEqual(updated["retry_queue"],["a-love-supreme"])
        self.assertFalse(updated["queue_paused"])
        self.assertIsNone(dispatch)

    def test_same_failed_run_is_counted_once(self):
        queue={"albums":[{"id":"mingus-ah-um"}]}
        state={"retry_queue":[],"failed":[],"completed":[],"consecutive_failures":1,
               "last_counted_failure_run_id":12345}
        updated,_=pause_failed_album(queue,state,"mingus-ah-um",12345)
        self.assertEqual(updated["consecutive_failures"],1)

    def test_publication_failure_is_distinguished_from_research_failure(self):
        queue={"albums":[{"id":"mingus-ah-um"}]}
        state={"retry_queue":[],"failed":[],"completed":[],"consecutive_failures":0}
        updated,_=pause_failed_album(queue,state,"mingus-ah-um",98765,"publication")
        self.assertIn("Publication/deployment validation failed",updated["pause_reason"])

    def test_unknown_album_is_rejected(self):
        with self.assertRaises(ValueError):
            pause_failed_album({"albums":[{"id":"mingus-ah-um"}]},{},"waltz-for-debby",12345)


if __name__ == "__main__":
    unittest.main()
