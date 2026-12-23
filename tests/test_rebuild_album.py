import unittest

from scripts.rebuild_album import normalize_song_title, duration_compatible, SPOTIFY_ID_RE


class RebuildAlbumTests(unittest.TestCase):
    def test_take_suffix_maps_to_composition(self):
        key, variant = normalize_song_title("Autumn Leaves (Take 3)")
        self.assertEqual(key, "autumn leaves")
        self.assertIn("take 3", variant.casefold())

    def test_arrangement_suffix_maps_but_is_preserved(self):
        key, variant = normalize_song_title("Night and Day, piano intro")
        self.assertEqual(key, "night and day")
        self.assertEqual(variant, "piano intro")

    def test_alternate_take_without_number_maps_to_composition(self):
        self.assertEqual(normalize_song_title("Flamenco Sketches (alternate take)"), ("flamenco sketches", "alternate take"))

    def test_remaster_suffix_is_not_a_new_composition(self):
        self.assertEqual(normalize_song_title("So What (5.0 mix)"), ("so what", None))

    def test_live_at_suffix_is_a_distinct_version_of_the_same_composition(self):
        parsed=normalize_song_title("So What (Live at Kurhaus, Den Haag, Holland – April 1960)")
        self.assertEqual(parsed[0],"so what")
        self.assertIn("live",parsed[1])
    def test_plain_title_has_no_variant(self):
        self.assertEqual(normalize_song_title("So What"), ("so what", None))

    def test_duration_tolerance_is_two_seconds(self):
        self.assertTrue(duration_compatible(100000, 102000))
        self.assertFalse(duration_compatible(100000, 102001))
        self.assertFalse(duration_compatible(None, 100000))

    def test_spotify_id_shape(self):
        self.assertTrue(SPOTIFY_ID_RE.fullmatch("1234567890123456789012"))
        self.assertFalse(SPOTIFY_ID_RE.fullmatch("not-a-spotify-id"))


if __name__ == "__main__":
    unittest.main()
