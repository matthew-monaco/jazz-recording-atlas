import unittest

from unittest.mock import patch

from scripts.build_pilot_catalog import (
    live_release_title,
    verify_studio_recording_identity,
)


class TestLiveReleaseGuard(unittest.TestCase):
    def test_detects_known_live_release_titles(self):
        self.assertTrue(live_release_title("Jazz on a Summer's Day"))
        self.assertTrue(live_release_title("Jazz on a Summer’s Day"))
        self.assertTrue(live_release_title("Live at the Village Vanguard"))
        self.assertTrue(live_release_title("Newport Jazz Festival 1958"))


    def test_rejects_recording_mbid_shared_with_live_soundtrack(self):
        client = object()
        recording = {"id": "recording-mbid", "title": "Moanin'"}
        with patch("scripts.build_pilot_catalog.lookup_entity", return_value={
            "id": "recording-mbid",
            "releases": [{"title": "Art Blakey and The Jazz Messengers"}, {"title": "Jazz on a Summer’s Day"}],
        }):
            resolved, note = verify_studio_recording_identity(client, recording)
        self.assertIsNone(resolved)
        self.assertIn("Jazz on a Summer", note)
        self.assertIn("provisional", note)

    def test_accepts_recording_mbid_when_release_history_is_studio_only(self):
        client = object()
        recording = {"id": "recording-mbid", "title": "So What"}
        with patch("scripts.build_pilot_catalog.lookup_entity", return_value={
            "id": "recording-mbid",
            "releases": [{"title": "Kind of Blue"}, {"title": "Kind of Blue (Legacy Edition)"}],
        }):
            resolved, note = verify_studio_recording_identity(client, recording)
        self.assertEqual(resolved["id"], "recording-mbid")
        self.assertIsNone(note)

    def test_keeps_identity_provisional_when_release_history_cannot_be_verified(self):
        client = object()
        recording = {"id": "recording-mbid", "title": "So What"}
        with patch("scripts.build_pilot_catalog.lookup_entity", return_value={"id": "recording-mbid"}):
            resolved, note = verify_studio_recording_identity(client, recording)
        self.assertIsNone(resolved)
        self.assertIn("Could not validate", note)

    def test_does_not_match_ordinary_titles_with_live_as_substring(self):
        self.assertFalse(live_release_title("Kind of Blue"))
        self.assertFalse(live_release_title("Alive!"))
        self.assertFalse(live_release_title("The Real Book"))


if __name__ == "__main__":
    unittest.main()
