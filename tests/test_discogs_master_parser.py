import io
import unittest
import xml.etree.ElementTree as ET

from scripts.parse_discogs_masters import iter_jazz_masters, parse_master


class DiscogsMasterParserTests(unittest.TestCase):
    def test_parses_master_main_release_and_source_metadata(self):
        element = ET.fromstring("""<master id="77">
          <main_release>1001</main_release><title>Kind of Blue</title><year>1959</year>
          <artists><artist><id>1</id><name>Miles Davis</name></artist></artists>
          <genres><genre>Jazz</genre></genres><styles><style>Modal</style></styles>
        </master>""")
        record = parse_master(element)
        self.assertEqual(record["discogs_master_id"], "77")
        self.assertEqual(record["main_release_discogs_id"], "1001")
        self.assertEqual(record["artists"][0]["name"], "Miles Davis")
        self.assertEqual(record["source_url"], "https://www.discogs.com/master/77")

    def test_streams_only_jazz_masters_and_respects_limit(self):
        xml = b"""<?xml version="1.0"?>
        <masters>
          <master id="1"><main_release>10</main_release><title>Jazz One</title>
            <genres><genre>Jazz</genre></genres></master>
          <master id="2"><main_release>20</main_release><title>Rock Two</title>
            <genres><genre>Rock</genre></genres></master>
          <master id="3"><main_release>30</main_release><title>Jazz Three</title>
            <styles><style>Hard Bop</style></styles></master>
        </masters>"""
        records = list(iter_jazz_masters(io.BytesIO(xml)))
        self.assertEqual([record["discogs_master_id"] for record in records], ["1", "3"])
        limited = list(iter_jazz_masters(io.BytesIO(xml), limit=1))
        self.assertEqual([record["discogs_master_id"] for record in limited], ["1"])


if __name__ == "__main__":
    unittest.main()
