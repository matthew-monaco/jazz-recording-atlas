import unittest

from scripts.build_pilot_catalog import live_release_title


class TestLiveReleaseGuard(unittest.TestCase):
    def test_detects_known_live_release_titles(self):
        self.assertTrue(live_release_title("Jazz on a Summer's Day"))
        self.assertTrue(live_release_title("Jazz on a Summer’s Day"))
        self.assertTrue(live_release_title("Live at the Village Vanguard"))
        self.assertTrue(live_release_title("Newport Jazz Festival 1958"))

    def test_does_not_match_ordinary_titles_with_live_as_substring(self):
        self.assertFalse(live_release_title("Kind of Blue"))
        self.assertFalse(live_release_title("Alive!"))
        self.assertFalse(live_release_title("The Real Book"))


if __name__ == "__main__":
    unittest.main()
