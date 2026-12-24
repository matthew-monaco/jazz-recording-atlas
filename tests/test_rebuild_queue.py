import unittest
from scripts.advance_rebuild_queue import advance_queue
from scripts.skip_failed_rebuild_album import skip_failed_album
from scripts.resolve_rebuild_request import resolve_request, load_dispatch
from scripts.prepare_rebuild_resume import prepare_resume

class RebuildQueueAutomationTests(unittest.TestCase):
    def setUp(self):
        self.queue={"albums":[
            {"id":"kind-of-blue","musicbrainz_release_group_id":"rg1","musicbrainz_release_id":"r1","expected_original_tracks":5},
            {"id":"time-out","musicbrainz_release_group_id":"rg2","musicbrainz_release_id":"r2","expected_original_tracks":7},
            {"id":"blue-train","musicbrainz_release_group_id":"rg3","musicbrainz_release_id":"r3","expected_original_tracks":5},
            {"id":"giant-steps","musicbrainz_release_group_id":"rg4","musicbrainz_release_id":"r4","expected_original_tracks":7}
        ]}
        self.state={"next_album_index":2,"completed":["kind-of-blue","time-out"],"failed":[]}

    def test_start_marker_is_fallback_after_dispatch_file_is_consumed(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            (base/"start.json").write_text(json.dumps({"album_id":"blue-train","publish_to_site":True,"auto_advance":False}))
            self.assertEqual(load_dispatch(base)["album_id"],"blue-train")
            self.assertFalse(load_dispatch(base)["auto_advance"])

    def test_dispatch_file_takes_priority_over_start_marker(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            (base/"start.json").write_text(json.dumps({"album_id":"blue-train"}))
            (base/"dispatch.json").write_text(json.dumps({"album_id":"time-out"}))
            self.assertEqual(load_dispatch(base)["album_id"],"time-out")

    def test_dispatch_can_opt_into_auto_advance(self):
        r=resolve_request(self.queue,self.state,{"album_id":"blue-train","publish_to_site":True,"auto_advance":True})
        self.assertEqual(r,{"album_id":"blue-train","publish_to_site":True,"auto_advance":True,"skip":False})

    def test_missing_dispatch_uses_next_pending_album(self):
        self.assertEqual(resolve_request(self.queue,self.state)["album_id"],"blue-train")

    def test_pending_publication_blocks_duplicate_research_requests(self):
        pending={"album_id":"blue-train","research_run_id":987}
        for event in ("push","schedule","workflow_dispatch"):
            result=resolve_request(self.queue,self.state,
                {"album_id":"blue-train","publish_to_site":True,"auto_advance":True},
                event_name=event,pending_publication=pending)
            self.assertTrue(result["skip"])
            self.assertEqual(result["album_id"],"")

    def test_scheduled_poll_uses_existing_dispatch(self):
        r=resolve_request(self.queue,self.state,{"album_id":"blue-train","publish_to_site":True,"auto_advance":True},event_name="schedule")
        self.assertEqual(r,{"album_id":"blue-train","publish_to_site":True,"auto_advance":True,"skip":False})

    def test_scheduled_poll_without_dispatch_is_a_clean_skip(self):
        self.assertEqual(resolve_request(self.queue,self.state,event_name="schedule"),
                         {"album_id":"","publish_to_site":True,"auto_advance":False,"skip":True})

    def test_manual_dispatch_can_choose_next_and_enable_auto_advance(self):
        r=resolve_request(self.queue,self.state,event_name="workflow_dispatch",inputs={"auto_advance":"true"})
        self.assertEqual(r["album_id"],"blue-train"); self.assertTrue(r["auto_advance"])

    def test_exhausted_queue_is_a_clean_skip(self):
        state={"next_album_index":4,"completed":["kind-of-blue","time-out","blue-train","giant-steps"]}
        self.assertTrue(resolve_request(self.queue,state)["skip"])

    def test_stale_push_dispatch_skips_failed_album_and_uses_next_pending(self):
        state={"next_album_index":2,"completed":["kind-of-blue","time-out"],
               "failed":["blue-train"],"retry_queue":[]}
        result=resolve_request(self.queue,state,
            {"album_id":"blue-train","publish_to_site":True,"auto_advance":True},
            event_name="push")
        self.assertEqual(result["album_id"],"giant-steps")
        self.assertFalse(result["skip"])

    def test_stale_push_dispatch_skips_completed_album(self):
        state={"next_album_index":1,"completed":["kind-of-blue","time-out"],"failed":[]}
        result=resolve_request(self.queue,state,
            {"album_id":"kind-of-blue","publish_to_site":True,"auto_advance":True},
            event_name="push")
        self.assertEqual(result["album_id"],"blue-train")
        self.assertFalse(result["skip"])

    def test_manual_dispatch_can_explicitly_retry_failed_album(self):
        state={"next_album_index":2,"completed":["kind-of-blue","time-out"],
               "failed":["blue-train"],"retry_queue":[]}
        result=resolve_request(self.queue,state,
            event_name="workflow_dispatch",inputs={"album_id":"blue-train"})
        self.assertEqual(result["album_id"],"blue-train")
        self.assertFalse(result["skip"])

    def test_unconfigured_album_is_rejected_before_research(self):
        queue={"albums":[{"id":"giant-steps","musicbrainz_release_group_id":None,"musicbrainz_release_id":None,"expected_original_tracks":7}]}
        with self.assertRaisesRegex(ValueError, "not configured"):
            resolve_request(queue, {"next_album_index":0}, {"album_id":"giant-steps"})

    def test_unknown_dispatch_id_is_rejected(self):
        with self.assertRaises(ValueError): resolve_request(self.queue,self.state,{"album_id":"missing"})

    def test_advance_dispatches_next_only_after_success(self):
        state,dispatch=advance_queue(self.queue,dict(self.state),"blue-train")
        self.assertEqual(state["completed"],["kind-of-blue","time-out","blue-train"])
        self.assertEqual(state["next_album_index"],3); self.assertEqual(dispatch["album_id"],"giant-steps")
        self.assertTrue(dispatch["auto_advance"])

    def test_advance_is_idempotent(self):
        state,dispatch=advance_queue(self.queue,dict(self.state),"blue-train")
        state2,dispatch2=advance_queue(self.queue,state,"blue-train")
        self.assertEqual(state2,state); self.assertEqual(dispatch2,dispatch)

    def test_unconfigured_next_album_blocks_instead_of_being_skipped(self):
        queue={"albums":[
            {"id":"blue-train","musicbrainz_release_group_id":"rg3","musicbrainz_release_id":"r3","expected_original_tracks":5},
            {"id":"giant-steps","musicbrainz_release_group_id":None,"musicbrainz_release_id":None,"expected_original_tracks":7}
        ]}
        state,dispatch=advance_queue(queue,{"next_album_index":0,"completed":[],"failed":[]},"blue-train")
        self.assertIsNone(dispatch)
        self.assertEqual(state["blocked_next_album"],"giant-steps")
        self.assertEqual(state["next_album_index"],1)
        self.assertNotIn("giant-steps",state["completed"])


    def test_failed_album_is_recorded_and_next_is_dispatched(self):
        state,dispatch=skip_failed_album(self.queue,dict(self.state),"blue-train",12345)
        self.assertEqual(state["failed"],["blue-train"])
        self.assertNotIn("blue-train",state["completed"])
        self.assertEqual(state["next_album_index"],3)
        self.assertEqual(dispatch["album_id"],"giant-steps")
        self.assertTrue(dispatch["publish_to_site"])
        self.assertTrue(dispatch["auto_advance"])

    def test_failed_album_does_not_skip_unconfigured_next_album(self):
        queue={"albums":[
            {"id":"blue-train","musicbrainz_release_group_id":"rg3","musicbrainz_release_id":"r3","expected_original_tracks":5},
            {"id":"giant-steps","musicbrainz_release_group_id":None,"musicbrainz_release_id":None,"expected_original_tracks":7}
        ]}
        state,dispatch=skip_failed_album(queue,{"next_album_index":0,"completed":[],"failed":[]},"blue-train",12345)
        self.assertIsNone(dispatch)
        self.assertEqual(state["failed"],["blue-train"])
        self.assertEqual(state["blocked_next_album"],"giant-steps")
        self.assertNotIn("giant-steps",state["completed"])

    def test_retry_queue_takes_priority_over_untouched_albums(self):
        state={"next_album_index":3,"completed":["kind-of-blue","time-out"],
               "failed":["blue-train"],"retry_queue":["blue-train","giant-steps"]}
        self.assertEqual(resolve_request(self.queue,state)["album_id"],"blue-train")

    def test_successful_retry_dispatches_next_failed_album_first(self):
        state={"next_album_index":3,"completed":["kind-of-blue","time-out"],
               "failed":["blue-train","giant-steps"],"retry_queue":["blue-train","giant-steps"]}
        updated,dispatch=advance_queue(self.queue,state,"blue-train")
        self.assertEqual(updated["failed"],["giant-steps"])
        self.assertEqual(updated["retry_queue"],["giant-steps"])
        self.assertEqual(updated["consecutive_failures"],0)
        self.assertEqual(dispatch["album_id"],"giant-steps")

    def test_failed_retry_moves_to_next_failed_album(self):
        state={"next_album_index":3,"completed":["kind-of-blue","time-out"],
               "failed":["blue-train","giant-steps"],"retry_queue":["blue-train","giant-steps"]}
        updated,dispatch=skip_failed_album(self.queue,state,"blue-train",12345)
        self.assertEqual(updated["retry_queue"],["giant-steps"])
        self.assertEqual(dispatch["album_id"],"giant-steps")

    def test_three_consecutive_failures_still_advance_to_next_album(self):
        state={"next_album_index":3,"completed":["kind-of-blue","time-out"],
               "failed":["blue-train","giant-steps"],"retry_queue":["blue-train","giant-steps"],
               "consecutive_failures":2}
        updated,dispatch=skip_failed_album(self.queue,state,"blue-train",12345)
        self.assertFalse(updated.get("queue_paused",False))
        self.assertEqual(updated["retry_queue"],["giant-steps"])
        self.assertEqual(dispatch["album_id"],"giant-steps")

    def test_late_duplicate_failure_does_not_undo_completed_album_or_dispatch(self):
        state={"next_album_index":3,"completed":["kind-of-blue","time-out","blue-train"],
               "failed":["blue-train"],"retry_queue":["giant-steps"]}
        updated,dispatch=skip_failed_album(self.queue,state,"blue-train",12345)
        self.assertIn("blue-train",updated["completed"])
        self.assertNotIn("blue-train",updated["failed"])
        self.assertEqual(updated["retry_queue"],["giant-steps"])
        self.assertIsNone(dispatch)

    def test_same_failed_run_is_counted_once(self):
        state={"next_album_index":2,"completed":["kind-of-blue","time-out"],
               "failed":[],"retry_queue":[],"consecutive_failures":1,
               "last_counted_failure_run_id":12345}
        updated,dispatch=skip_failed_album(self.queue,state,"blue-train",12345)
        self.assertEqual(updated["consecutive_failures"],1)
        self.assertEqual(dispatch["album_id"],"giant-steps")

    def test_prepare_resume_retries_failed_albums_in_original_queue_order(self):
        state={"next_album_index":4,"completed":["kind-of-blue","time-out"],
               "failed":["blue-train","giant-steps"],"queue_paused":True,
               "pause_reason":"failure threshold reached"}
        updated,dispatch=prepare_resume(self.queue,state)
        self.assertFalse(updated["queue_paused"])
        self.assertEqual(updated["retry_queue"],["blue-train","giant-steps"])
        self.assertEqual(dispatch["album_id"],"blue-train")
        self.assertTrue(dispatch["auto_advance"])
        self.assertNotIn("pause_reason",updated)

    def test_prepare_resume_rejects_empty_retry_queue(self):
        with self.assertRaisesRegex(ValueError,"No failed"):
            prepare_resume(self.queue,{"completed":["kind-of-blue"],"failed":[]})

    def test_final_album_exhausts_queue(self):
        state={"next_album_index":3,"completed":["kind-of-blue","time-out","blue-train"],"failed":[]}
        state,dispatch=advance_queue(self.queue,state,"giant-steps")
        self.assertIsNone(dispatch); self.assertEqual(state["next_album_index"],4)

if __name__ == "__main__": unittest.main()
