import unittest
from scripts.export_site import personnel_applies_to_track


class TestTrackSpecificPersonnelApplicability(unittest.TestCase):
    def test_kind_of_blue_piano_exception(self):
        self.assertTrue(personnel_applies_to_track("except on Freddie Freeloader", "So What"))
        self.assertFalse(personnel_applies_to_track("except on Freddie Freeloader", "Freddie Freeloader"))
        self.assertTrue(personnel_applies_to_track("on Freddie Freeloader only", "Freddie Freeloader"))
        self.assertFalse(personnel_applies_to_track("on Freddie Freeloader only", "Blue in Green"))

    def test_unqualified_session_personnel_apply_to_session_tracks(self):
        self.assertTrue(personnel_applies_to_track(None, "All Blues"))
        self.assertTrue(personnel_applies_to_track("", "Moanin'"))


if __name__ == "__main__":
    unittest.main()
