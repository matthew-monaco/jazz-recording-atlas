"""Tests streaming Discogs XML parsing and extraction of Jazz release and track-credit data."""

import io
import unittest

from scripts.parse_discogs import (
    is_jazz_release, iter_jazz_releases, parse_duration, parse_release,
)


FIXTURE = b"""<?xml version="1.0" encoding="UTF-8"?>
<releases>
  <release id="100" master_id="10" status="Accepted">
    <title>Kind of Blue</title>
    <country>US</country>
    <formats><format name="Vinyl" qty="2"><descriptions><description>LP</description><description>Album</description></descriptions></format></formats>
    <formats><format name="Vinyl" qty="2"><descriptions><description>LP</description><description>Album</description></descriptions></format></formats>
    <released>1959-08-17</released>
    <genres><genre>Jazz</genre></genres>
    <styles><style>Modal</style></styles>
    <artists><artist><id>1</id><name>Miles Davis</name></artist></artists>
    <extraartists>
      <artist><id>2</id><name>John Coltrane</name><role>Tenor Saxophone</role><tracks>A1 to A5</tracks></artist>
    </extraartists>
    <labels><label id="5" name="Columbia" catno="CL 1355"/></labels>
    <identifiers><identifier type="Barcode" value="0123456789"/></identifiers>
    <tracklist>
      <track position="A1">
        <position>A1</position><title>So What</title><duration>9:22</duration>
        <artists><artist><id>1</id><name>Miles Davis</name></artist></artists>
        <extraartists><artist><id>3</id><name>Cannonball Adderley</name><role>Alto Saxophone</role></artist></extraartists>
      </track>
      <track position="A2">
        <title>Freddie Freeloader</title><duration>9:46</duration>
        <sub_tracks>
          <track position="A2a"><title>Intro</title><duration>0:15</duration></track>
        </sub_tracks>
      </track>
    </tracklist>
  </release>
  <release id="200">
    <title>Rock Album</title><genres><genre>Rock</genre></genres>
    <tracklist><track><title>Song</title><duration>3:00</duration></track></tracklist>
  </release>
  <release id="300">
    <title>Jazz-Funk Single</title><genres><genre>Funk / Soul</genre></genres>
    <styles><style>Jazz-Funk</style></styles>
    <tracklist><track><title>Groove</title><duration>4:00</duration></track></tracklist>
  </release>
</releases>
"""


class DiscogsParserTests(unittest.TestCase):
    def test_duration_parser(self):
        self.assertEqual(parse_duration("9:22"), 562000)
        self.assertEqual(parse_duration("1:02:03"), 3723000)
        self.assertIsNone(parse_duration(None))
        self.assertIsNone(parse_duration("99:99"))

    def test_parses_release_and_track_level_credits(self):
        import xml.etree.ElementTree as ET
        release = ET.fromstring(FIXTURE).find("release")
        record = parse_release(release)
        self.assertEqual(record["discogs_release_id"], "100")
        self.assertEqual(record["released"], "1959-08-17")
        self.assertEqual(record["formats"][0]["name"], "Vinyl")
        self.assertEqual(record["formats"][0]["descriptions"], ["LP", "Album"])
        self.assertEqual(record["formats"][0]["name"], "Vinyl")
        self.assertEqual(record["formats"][0]["descriptions"], ["LP", "Album"])
        self.assertEqual(record["labels"][0]["catalog_number"], "CL 1355")
        self.assertEqual(record["credits"][0]["role"], "Tenor Saxophone")
        self.assertEqual(record["credits"][0]["tracks"], "A1 to A5")
        self.assertEqual(record["tracks"][0]["title"], "So What")
        self.assertEqual(record["tracks"][0]["credits"][0]["name"], "Cannonball Adderley")
        self.assertEqual(record["tracks"][0]["credits"][0]["role"], "Alto Saxophone")
        self.assertEqual(record["tracks"][1]["title"], "Freddie Freeloader")
        self.assertEqual(record["tracks"][2]["title"], "Intro")

    def test_streaming_filter_includes_jazz_genre_and_jazz_styles(self):
        records = list(iter_jazz_releases(io.BytesIO(FIXTURE)))
        self.assertEqual([record["discogs_release_id"] for record in records], ["100", "300"])
        self.assertTrue(all(is_jazz_release(record) for record in records))

    def test_streaming_limit(self):
        records = list(iter_jazz_releases(io.BytesIO(FIXTURE), limit=1))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["discogs_release_id"], "100")


if __name__ == "__main__":
    unittest.main()
