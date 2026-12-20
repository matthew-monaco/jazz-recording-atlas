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
        self.assertEqual(section_links(wikitext, allow_unheaded_discography=True), ["Boogie Woogie on St. Louis Blues"])

    def test_artist_article_prose_does_not_expand_to_every_link(self):
        wikitext = """
        Earl Hines was a jazz pianist. His discography is discussed in several sources.
        == Biography ==
        [[Unrelated book]]
        == References ==
        [[Unrelated article]]
        """
        self.assertEqual(section_links(wikitext), [])


if __name__ == "__main__":
    unittest.main()
