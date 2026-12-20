import unittest

from scripts.discover_wikipedia_sources import classify_url, extract_citations, urls_in


class WikipediaSourceDiscoveryTests(unittest.TestCase):
    def test_extracts_multiple_refs_and_preserves_locator_text(self):
        text = """
        == Background ==
        <ref>{{cite book |title=Blue Note sessions |publisher=Example Press
        |url=https://example.org/book}}</ref>
        == Recording ==
        <ref>{{cite web |title=Tom Lord |url=https://www.lordisco.com/tjd/help/introduction.html}}</ref>
        """
        citations = extract_citations(text)
        self.assertEqual(len(citations), 2)
        self.assertIn("Blue Note sessions", citations[0]["display_text"])
        self.assertEqual(citations[0]["urls"], ["https://example.org/book"])
        self.assertIn("tom_lord_tjd", citations[1]["source_categories"])
        self.assertEqual(citations[0]["section_title"], "Background")
        self.assertEqual(citations[1]["section_title"], "Recording")

    def test_named_reference_reuse_is_preserved(self):
        citations = extract_citations('<ref name="liner" />')
        self.assertEqual(citations[0]["ref_name"], "liner")
        self.assertTrue(citations[0]["named_reference_reuse"])

    def test_classifies_known_discography_sources(self):
        self.assertEqual(classify_url("https://jazzdiscography.com/Artists/foo"), "jazz_discography_project")
        self.assertEqual(classify_url("https://www.discogs.com/release/123"), "discogs")
        self.assertEqual(classify_url("https://archive.org/details/example"), "archive")

    def test_url_extraction_deduplicates_and_trims_punctuation(self):
        self.assertEqual(
            urls_in("See https://example.org/a, and https://example.org/a."),
            ["https://example.org/a"],
        )


if __name__ == "__main__":
    unittest.main()
