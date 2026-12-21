import unittest

from scripts.audit_wikipedia_source_leads import build_inventory


class WikipediaSourceInventoryTests(unittest.TestCase):
    def test_reads_section_scoped_citations_from_album_metadata_collector(self):
        records = [{
            "page_title": "Example Jazz Album",
            "page_id": 123,
            "revision_id": 456,
            "section_citations": {
                "Recording": [
                    "{{cite web|title=Sessionography|url=https://www.jazzdisco.org/example/}}",
                    "{{cite web|title=Label archive|url=https://www.bluenote.com/example/}}",
                ],
                "Personnel": [
                    "{{cite web|title=MusicBrainz release|url=https://musicbrainz.org/release/example}}",
                ],
            },
        }]
        report = build_inventory(records)
        self.assertEqual(report["pagesRetrieved"], 1)
        self.assertEqual(report["totalCitations"], 3)
        self.assertGreaterEqual(report["uniqueDomains"], 3)
        domains = {item["domain"]: item for item in report["domains"]}
        self.assertIn("jazzdisco.org", domains)
        self.assertIn("bluenote.com", domains)
        self.assertIn("musicbrainz.org", domains)
        self.assertEqual(report["pages"][0]["citationCount"], 3)


if __name__ == "__main__":
    unittest.main()
