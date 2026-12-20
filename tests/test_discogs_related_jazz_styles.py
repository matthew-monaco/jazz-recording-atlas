"""Tests the Jazz-style classification rules used when filtering Discogs release records."""

import unittest

from scripts.parse_discogs import is_jazz_release


class DiscogsRelatedJazzStyleTests(unittest.TestCase):
    def test_recognizes_related_jazz_styles_without_generic_jazz_label(self):
        for style in (
            "Bebop", "Hard Bop", "Cool Jazz", "Free Jazz", "Modal Jazz",
            "Afro-Cuban Jazz", "Gypsy Jazz", "Jazz-Funk", "Third Stream",
            "Ethio-Jazz", "Bossa Nova", "Ragtime", "Swing",
        ):
            with self.subTest(style=style):
                self.assertTrue(is_jazz_release({"genres": ["Electronic"], "styles": [style]}))

    def test_does_not_admit_unrelated_styles_by_broad_word_match(self):
        for style in ("House", "Techno", "Disco", "Ambient", "Vocal"):
            with self.subTest(style=style):
                self.assertFalse(is_jazz_release({"genres": ["Electronic"], "styles": [style]}))

    def test_keeps_explicit_jazz_genre(self):
        self.assertTrue(is_jazz_release({"genres": ["Jazz"], "styles": []}))


if __name__ == "__main__":
    unittest.main()
