"""Tests source-domain inventory and classification for Wikipedia citation research."""

import unittest

from scripts.audit_wikipedia_source_leads import build_inventory


class WikipediaSourceInventoryTests(unittest.TestCase):
    def test_aggregates_citation_domains_categories_and_page_counts(self):
        records = [
            {
                "page_title": "Album One",
                "page_id": 1,
                "revision_id": 11,
                "citations": [
                    {
                        "display_text": "Liner notes",
                        "urls": ["https://example.org/liner", "https://www.example.org/credits"],
                        "source_categories": ["specialist_or_industry_source"],
                    },
                    {
                        "display_text": "Library record",
                        "urls": ["https://archive.org/details/item"],
                        "source_categories": ["archive"],
                    },
                ],
                "external_links": [
                    {"url": "https://example.org/liner", "source_category": "specialist_or_industry_source"}
                ],
            },
            {
                "page_title": "Album Two",
                "page_id": 2,
                "revision_id": 22,
                "citations": [
                    {
                        "display_text": "Another liner note",
                        "urls": ["https://example.org/liner"],
                        "source_categories": ["specialist_or_industry_source"],
                    },
                    {"display_text": "Book citation without a URL", "urls": [], "source_categories": []}
                ],
                "external_links": [],
            },
        ]
        report = build_inventory(records)
        self.assertEqual(report["pagesRetrieved"], 2)
        self.assertEqual(report["totalCitations"], 4)
        self.assertEqual(report["citationSourceCategoryCounts"]["no_external_url"], 1)
        self.assertEqual(report["uniqueDomains"], 2)
        example = next(item for item in report["domains"] if item["domain"] == "example.org")
        self.assertEqual(example["pageCount"], 2)
        self.assertEqual(example["citationUrlCount"], 3)
        self.assertEqual(example["externalLinkCount"], 1)
        self.assertIn("specialist_or_industry_source", example["sourceCategories"])

    def test_unavailable_pages_are_not_counted_as_empty_results(self):
        report = build_inventory([{"page_title": "Blocked page", "error": "HTTP 403"}])
        self.assertEqual(report["pagesUnavailable"], 1)
        self.assertEqual(report["pagesRetrieved"], 0)
        self.assertEqual(report["totalCitations"], 0)


if __name__ == "__main__":
    unittest.main()
