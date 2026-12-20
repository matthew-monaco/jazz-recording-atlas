"""Tests extraction and normalization of structured album and track metadata from Wikipedia pages."""

import unittest

from scripts.collect_wikipedia_album_metadata import extract_page, clean


class WikipediaAlbumMetadataTests(unittest.TestCase):
    def test_clean_wikitext(self):
        self.assertEqual(clean("[[Miles Davis]]"), "Miles Davis")

    def test_extracts_revision_identity_and_separate_tracklists(self):
        wikitext = """
        {{Infobox album
        | name = Example Album
        | artist = Example Artist
        | released = 1959
        | recorded = March 2, 1959
        | studio = Columbia 30th Street Studio
        | genre = Jazz
        | label = Columbia
        | producer = Example Producer
        }}
        == Original release ==
        {{Track listing
        | title1 = First Tune
        | length1 = 5:12
        | writer1 = Composer One
        | composer1 = Composer One
        | title2 = Second Tune
        | length2 = 7:03
        | music2 = Composer Two
        | writers2 = Composer Two
        | lyricist2 = Lyricist Two
        }}
        == Reissue bonus tracks ==
        {{Track listing
        | title1 = Alternate First Tune
        | length1 = 5:20
        | note1 = alternate take
        }}
        == Personnel ==
        <ref>{{cite web |title=Session notes |url=https://example.org/session}}</ref>
        """

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "query": {
                        "pages": [{
                            "pageid": 10,
                            "title": "Example Album",
                            "canonicalurl": "https://en.wikipedia.org/wiki/Example_Album",
                            "revisions": [{
                                "revid": 20,
                                "timestamp": "2026-12-20T00:00:00Z",
                                "slots": {"main": {"content": wikitext}},
                            }],
                        }]
                    }
                }

        class Session:
            def get(self, *args, **kwargs):
                self.params = kwargs["params"]
                return Response()

        session = Session()
        record = extract_page("Example Album", session)
        self.assertEqual(session.params["prop"], "info|revisions")
        self.assertEqual(session.params["rvprop"], "ids|timestamp|content")
        self.assertEqual(record["album_fields"]["studio"], "Columbia 30th Street Studio")
        self.assertEqual(record["album_fields"]["recorded"], "March 2, 1959")
        self.assertEqual(len(record["tracks"]), 3)
        self.assertEqual(record["tracks"][0]["title"], "First Tune")
        self.assertEqual(record["tracks"][0]["length"], "5:12")
        self.assertEqual(record["tracks"][0]["writer"], "Composer One")
        self.assertEqual(record["tracks"][0]["composer"], "Composer One")
        self.assertEqual(record["tracks"][1]["music"], "Composer Two")
        self.assertEqual(record["tracks"][1]["writers"], "Composer Two")
        self.assertEqual(record["tracks"][1]["lyricist"], "Lyricist Two")
        self.assertEqual(record["tracks"][2]["tracklist_index"], 2)
        self.assertEqual(record["tracks"][2]["track_number"], 1)
        self.assertEqual(record["tracks"][2]["note"], "alternate take")
        self.assertEqual(record["revision_id"], 20)
        self.assertEqual(record["revision_timestamp"], "2026-12-20T00:00:00Z")
        self.assertEqual(record["source_url"], "https://en.wikipedia.org/wiki/Example_Album")
        self.assertEqual(record["source_license"], "CC BY-SA 4.0")
        self.assertIn("revision 20", record["source_attribution"])
        self.assertIn("https://example.org/session", record["section_citations"]["Personnel"])


if __name__ == "__main__":
    unittest.main()
