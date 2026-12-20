"""Tests citation extraction and source classification for the Wikipedia research-queue generator."""

import unittest

from scripts.discover_wikipedia_sources import classify_url, extract_citations, fetch_page, urls_in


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


    def test_fetch_page_preserves_revision_and_section_citation(self):
        class FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "parse": {
                        "title": "Kind of Blue",
                        "pageid": 123,
                        "revid": 456,
                        "wikitext": '== Recording ==\n<ref>{{cite web |title=Session notes |url=https://www.lordisco.com/tjd/help/introduction.html}}</ref>',
                        "externallinks": ["https://www.lordisco.com/tjd/help/introduction.html"],
                        "sections": [{"index": "1", "line": "Recording", "anchor": "Recording"}],
                    }
                }

        class FakeSession:
            def get(self, *args, **kwargs):
                return FakeResponse()

        record = fetch_page("Kind of Blue", FakeSession())
        self.assertEqual(record["page_id"], 123)
        self.assertEqual(record["revision_id"], 456)
        self.assertEqual(record["citation_count"], 1)
        self.assertEqual(record["citations"][0]["section_title"], "Recording")
        self.assertTrue(record["external_links"][0]["appears_in_ref"])

    def test_named_reference_reuse_is_preserved(self):
        citations = extract_citations('<ref name="liner" />')
        self.assertEqual(citations[0]["ref_name"], "liner")
        self.assertTrue(citations[0]["named_reference_reuse"])

    def test_classifies_known_discography_sources(self):
        self.assertEqual(classify_url("https://jazzdiscography.com/Artists/foo"), "brian_discography_site")
        self.assertEqual(classify_url("https://www.discogs.com/release/123"), "discogs")
        self.assertEqual(classify_url("https://archive.org/details/example"), "archive")
        self.assertEqual(classify_url("https://vinylstandard.com/data/albums.json"), "curated_album_review_dataset")
        self.assertEqual(classify_url("https://www.loc.gov/item/example"), "institutional_archive")
        self.assertEqual(classify_url("https://worldradiohistory.com/Archive-All-Music"), "periodical_archive")

    def test_url_extraction_deduplicates_and_trims_punctuation(self):
        self.assertEqual(
            urls_in("See https://example.org/a, and https://example.org/a."),
            ["https://example.org/a"],
        )


    def test_classifies_more_citation_source_families(self):
        self.assertEqual(classify_url("https://web.archive.org/web/2020/example"), "web_archive_mirror")
        self.assertEqual(classify_url("https://worldradiohistory.com/archive.pdf"), "periodical_archive")
        self.assertEqual(classify_url("https://www.loc.gov/item/example"), "institutional_archive")
        self.assertEqual(classify_url("https://www.billboard.com/charts/example"), "chart_and_trade")
        self.assertEqual(classify_url("https://www.allaboutjazz.com/example"), "specialist_press")
        self.assertEqual(classify_url("https://www.columbiajazz.com/example"), "label_or_artist")
        self.assertEqual(classify_url("https://www.ripm.org/journal"), "periodical_index")
        self.assertEqual(classify_url("https://www.rilm.org/"), "music_bibliography")
if __name__ == "__main__":
    unittest.main()
