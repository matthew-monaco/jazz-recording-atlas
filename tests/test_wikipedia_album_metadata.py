import unittest

from scripts.collect_wikipedia_album_metadata import extract_page, clean


class WikipediaAlbumMetadataTests(unittest.TestCase):
    def test_clean_wikitext(self):
        self.assertEqual(clean("[[Miles Davis]]"), "Miles Davis")

    def test_extracts_album_and_multiple_track_fields_from_one_page(self):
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
        == Track listing ==
        {{Track listing
        | title1 = First Tune
        | length1 = 5:12
        | writer1 = Composer One
        | title2 = Second Tune
        | length2 = 7:03
        | music2 = Composer Two
        }}
        == Personnel ==
        <ref>{{cite web |title=Session notes |url=https://example.org/session}}</ref>
        """
        class Response:
            def raise_for_status(self): pass
            def json(self):
                return {"parse":{"title":"Example Album","pageid":10,"revid":20,"wikitext":wikitext}}
        class Session:
            def get(self,*args,**kwargs): return Response()
        record=extract_page("Example Album",Session())
        self.assertEqual(record["album_fields"]["studio"],"Columbia 30th Street Studio")
        self.assertEqual(record["album_fields"]["recorded"],"March 2, 1959")
        self.assertEqual(len(record["tracks"]),2)
        self.assertEqual(record["tracks"][0]["title"],"First Tune")
        self.assertEqual(record["tracks"][0]["length"],"5:12")
        self.assertEqual(record["tracks"][0]["writer"],"Composer One")
        self.assertEqual(record["tracks"][1]["music"],"Composer Two")
        self.assertEqual(record["revision_id"],20)
        self.assertIn("https://example.org/session",record["section_citations"]["Personnel"])


if __name__ == "__main__":
    unittest.main()
