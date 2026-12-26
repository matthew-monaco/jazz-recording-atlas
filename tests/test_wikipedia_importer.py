import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import import_wikipedia_albums as importer

SAMPLE = r"""
{{Infobox album
| name = Test Jazz Album
| artist = Miles Davis
| released = 1954
| recorded = May 19, 1953<br />March 15, 1954
| label = [[Prestige Records]]
}}
== Track listing ==
'''Side one'''
{| class="wikitable"
! No. !! Title !! Writer(s) !! Length
|-
| 1. || "Tune Up" || [[Miles Davis]] || 3:51
|-
| 2. || "When Lights Are Low" || [[Benny Carter]], [[Spencer Williams]] || 3:24
|}
'''Side two'''
{| class="wikitable"
! No. !! Title !! Writer(s) !! Length
|-
| 1. || "Blue Haze" || Miles Davis || 6:05
|}
== Personnel ==
* [[Miles Davis]] – [[trumpet]]
* [[John Lewis]] – [[piano]] (Side one, 1)
* [[Charles Mingus]] – piano (Side one, 2)
* [[Horace Silver]] – piano (Side two)
* [[Percy Heath]] – bass
"""

class WikipediaImporterTests(unittest.TestCase):
    def test_accepts_only_english_wikipedia_article_urls(self):
        self.assertEqual(importer.page_title_from_url("https://en.wikipedia.org/wiki/Miles_Davis,_Vol._3"), "Miles Davis, Vol. 3")
        with self.assertRaises(importer.ImportProblem):
            importer.page_title_from_url("https://example.com/wiki/Album")
        with self.assertRaises(importer.ImportProblem):
            importer.page_title_from_url("https://en.wikipedia.org/wiki/Category:Jazz")

    def test_extracts_track_tables_and_side_context(self):
        section = importer.section_text(SAMPLE, "Track listing")
        tracks = importer.parse_track_tables(section)
        self.assertEqual([t["track_name"] for t in tracks], ["Tune Up", "When Lights Are Low", "Blue Haze"])
        self.assertEqual([t["track_duration"] for t in tracks], ["3:51", "3:24", "6:05"])
        self.assertEqual([t["side"] for t in tracks], ["one", "one", "two"])

    def test_personnel_assignment_respects_sides_and_track_numbers(self):
        roster, scoped = importer.parse_personnel(SAMPLE)
        tracks = importer.parse_track_tables(importer.section_text(SAMPLE, "Track listing"))
        self.assertTrue(scoped)
        first = importer.personnel_for_track(roster, tracks[0])
        second = importer.personnel_for_track(roster, tracks[1])
        third = importer.personnel_for_track(roster, tracks[2])
        self.assertIn({"name": "John Lewis", "instrument": "piano"}, first)
        self.assertNotIn({"name": "John Lewis", "instrument": "piano"}, second)
        self.assertIn({"name": "Charles Mingus", "instrument": "piano"}, second)
        self.assertIn({"name": "Horace Silver", "instrument": "piano"}, third)
        self.assertIn({"name": "Percy Heath", "instrument": "bass"}, first)
        self.assertIn({"name": "Percy Heath", "instrument": "bass"}, third)

    def test_builds_album_records_with_per_side_recording_dates(self):
        records = importer.parse_album("https://en.wikipedia.org/wiki/Test_Jazz_Album", "Test Jazz Album", SAMPLE)
        self.assertEqual(len(records), 3)
        self.assertEqual(records[0]["recording_date"], "May 19, 1953")
        self.assertEqual(records[2]["recording_date"], "March 15, 1954")
        self.assertEqual(records[0]["composer"], "Miles Davis")
        self.assertEqual(records[0]["lyricist"], "NOT APPLICABLE")
        self.assertEqual(records[1]["composer"], "Benny Carter")
        self.assertEqual(records[1]["lyricist"], "Spencer Williams")
        self.assertIn("side/track assignments", records[0]["personnel_status"].lower())

    def test_supports_bullet_track_lists(self):
        section = """
* "Late Show" (Hank Mobley) - 7:08
* "Carol's Interlude" [Alternative Take] (Mobley) - 6:14
"""
        tracks = importer.parse_bullet_track_listing(section)
        self.assertEqual([item["track_name"] for item in tracks], [
            "Late Show", "Carol's Interlude [Alternative Take]"
        ])
        self.assertEqual([item["track_duration"] for item in tracks], ["7:08", "6:14"])
        self.assertEqual(tracks[0]["writers"], ["Hank Mobley"])

    def test_supports_multiple_musicians_grouped_under_one_instrument(self):
        roster, scoped = importer.parse_personnel("""
== Personnel ==
* Donald Byrd (tracks 1–2), Bill Hardman (track 3) - trumpet
""")
        self.assertTrue(scoped)
        first = importer.personnel_for_track(roster, {"album_number": 1, "side": "", "side_number": None})
        third = importer.personnel_for_track(roster, {"album_number": 3, "side": "", "side_number": None})
        self.assertIn({"name": "Donald Byrd", "instrument": "trumpet"}, first)
        self.assertNotIn({"name": "Bill Hardman", "instrument": "trumpet"}, first)
        self.assertIn({"name": "Bill Hardman", "instrument": "trumpet"}, third)

    def test_maps_recording_dates_to_explicit_track_numbers(self):
        raw = "July 11, 1958 (#1, 3) December 26, 1958 (#2, 4)"
        mapping = importer.parse_recording_date_map(raw)
        self.assertEqual(mapping, {
            1: "July 11, 1958", 3: "July 11, 1958",
            2: "December 26, 1958", 4: "December 26, 1958"
        })

    def test_unknown_writer_role_is_flagged_instead_of_guessed(self):
        composer, lyricist, note = importer.credits_for_track("Unknown Tune", ["A. Writer", "B. Writer"])
        self.assertEqual(composer, "A. Writer; B. Writer")
        self.assertEqual(lyricist, "CATEGORY LYRICIST NOT FOUND")
        self.assertIn("requires review", note)

    def test_duplicate_source_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tracks.json"
            path.write_text(json.dumps({"schema_version": "1.0", "tracks": [{
                "source_url": "https://en.wikipedia.org/wiki/Miles_Davis,_Vol._3",
                "album_title": "Miles Davis, Vol. 3", "album_artist": "Miles Davis"
            }]}), encoding="utf-8")
            with patch.object(importer, "fetch_wikitext") as fetch:
                report = importer.import_urls(["https://en.wikipedia.org/wiki/Miles_Davis,_Vol._3"], path, dry_run=True)
            fetch.assert_not_called()
            self.assertEqual(report["results"][0]["status"], "duplicate")
            self.assertEqual(report["new_tracks"], 0)

if __name__ == "__main__":
    unittest.main()
