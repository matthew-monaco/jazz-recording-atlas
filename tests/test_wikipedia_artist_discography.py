"""Tests artist-scoped Wikipedia discography link discovery without network access."""

import unittest

from scripts.discover_wikipedia_artist_discography import section_links


class WikipediaArtistDiscographyTests(unittest.TestCase):
    def test_only_collects_album_links_from_discography_sections(self):
        wikitext = """
        == Biography ==
        [[Unrelated book]]
        == Discography ==
        * [[The Earl Hines Collection]]
        * [[Earl Hines Plays Duke Ellington|Plays Duke Ellington]]
        * [[Category:Jazz]]
        == References ==
        [[Unrelated article]]
        """
        self.assertEqual(
            section_links(wikitext),
            ["The Earl Hines Collection", "Earl Hines Plays Duke Ellington"],
        )

    def test_discography_page_with_unheaded_links(self):
        wikitext = "Earl Hines discography: [[Boogie Woogie on St. Louis Blues]]"
        self.assertEqual(section_links(wikitext), ["Boogie Woogie on St. Louis Blues"])


if __name__ == "__main__":
    unittest.main()
