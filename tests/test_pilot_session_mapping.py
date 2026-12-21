import unittest

from scripts.enrich_pilot_hierarchical import (
    applies_to_track,
    fetch_rvg_session,
    session_locator_for_group,
    personnel_section_groups,
    recording_section_groups,
    parse_recorded_period,
    personnel_lines,
    fetch_jazzdisco_track_map,
)


class TestPilotSessionMapping(unittest.TestCase):


    def test_moanin_wikipedia_personnel_section_is_parsed_as_musicians(self):
        wikitext = """
== Personnel ==
=== Art Blakey and the Jazz Messengers ===
* [[Lee Morgan]] – trumpet
* [[Benny Golson]] – tenor saxophone
* [[Bobby Timmons]] – piano
* [[Jymie Merritt]] – bass
* [[Art Blakey]] – drums
=== Technical personnel ===
* [[Alfred Lion]] – producer
* [[Rudy Van Gelder]] – recording engineer, mastering
"""
        roster, locators = personnel_lines(wikitext)
        self.assertEqual(len(roster), 5)
        self.assertEqual({p["name"] for p in roster},
                         {"Lee Morgan", "Benny Golson", "Bobby Timmons", "Jymie Merritt", "Art Blakey"})
        self.assertTrue(all("producer" not in p["instrument"] for p in roster))

    def test_jazzdisco_time_out_track_date_blocks_are_verified(self):
        html = """
        <h3>The Dave Brubeck Quartet - Time Out Columbia CL 1397</h3>
        <p>NYC, June 25, 1959</p>
        <p>Kathy's Waltz; Three To Get Ready; Everybody's Jumpin'</p>
        <p>NYC, July 1, 1959</p>
        <p>Take Five; Strange Meadowlark</p>
        <p>NYC, August 18, 1959</p>
        <p>Blue Rondo A La Turk; Pick Up Sticks</p>
        """
        class Response:
            text = html
            def raise_for_status(self): pass
        class Session:
            def get(self, url, timeout=45): return Response()
        album = {"album": "Time Out"}
        groups = [
            {"date": "1959-06-25", "tracks": ["Kathy's Waltz", "Three to Get Ready", "Everybody's Jumpin'"]},
            {"date": "1959-07-01", "tracks": ["Take Five", "Strange Meadow Lark"]},
            {"date": "1959-08-18", "tracks": ["Blue Rondo à la Turk", "Pick Up Sticks"]},
        ]
        result = fetch_jazzdisco_track_map(Session(), "https://example.test/time-out", album, groups)
        self.assertEqual(result["match_status"], "verified")

    def test_iso_session_date_keeps_day_precision(self):
        self.assertEqual(parse_recorded_period("1958-10-30"), ("1958-10-30", "day"))
        self.assertEqual(parse_recorded_period("1958-10"), ("1958-10", "month"))

    def test_kind_of_blue_recording_section_maps_tracks_to_both_dates(self):
        wikitext = """
== Recording ==
Kind of Blue was recorded on three-track tape in two sessions.
On March 2, 1959, the tracks "So What", "Freddie Freeloader", and "Blue in Green" were recorded for side one of the original LP, and on April 22 the tracks "All Blues" and "Flamenco Sketches" were recorded, making up side two.
"""
        groups = recording_section_groups(wikitext)
        self.assertEqual(
            [(g["date"], g["track_titles"]) for g in groups],
            [
                ("1959-03-02", ["So What", "Freddie Freeloader", "Blue in Green"]),
                ("1959-04-22", ["All Blues", "Flamenco Sketches"]),
            ],
        )

    def test_giant_steps_personnel_groups_keep_session_track_numbers_separate(self):
        wikitext = """
== Personnel ==
Thursday, March 26, 1959 (Tracks 8, 9, 13, 14)
* [[John Coltrane]] – tenor saxophone
* [[Cedar Walton]] – piano
* [[Paul Chambers]] – bass
* [[Lex Humphries]] – drums

Monday, May 4, 1959 (Tracks 3, 4, 11) & Tuesday, May 5, 1959 (Tracks 1, 2, 5, 7, 10, 12, 15)
* [[John Coltrane]] – tenor saxophone
* [[Tommy Flanagan]] – piano
* [[Paul Chambers]] – bass
* [[Art Taylor]] – drums

Wednesday, December 2, 1959 (Track 6)
* [[John Coltrane]] – tenor saxophone
* [[Wynton Kelly]] – piano
* [[Paul Chambers]] – bass
* [[Jimmy Cobb]] – drums
"""
        groups = personnel_section_groups(wikitext)
        self.assertEqual([g["date"] for g in groups],
                         ["1959-03-26", "1959-05-04", "1959-05-05", "1959-12-02"])
        self.assertEqual([g["track_numbers"] for g in groups],
                         [[8, 9, 13, 14], [3, 4, 11], [1, 2, 5, 7, 10, 12, 15], [6]])
        self.assertIn("Cedar Walton", [p["name"] for p in groups[0]["personnel"]])
        self.assertIn("Wynton Kelly", [p["name"] for p in groups[3]["personnel"]])


    def test_rudy_van_gelder_session_source_confirms_moanin_original_session(self):
        html = """
        <p>Date: | Thursday, October 30, 1958</p>
        <p>Label/Number: | Blue Note 4003</p>
        <p>Personnel: | Art Blakey (d) Lee Morgan (tp) Benny Golson (ts) Bobby Timmons (p) Jymie Merritt (b)</p>
        <p>Tracks: | Are You Real / Moanin’ / The Drum Miniature Suite: (Drum Thunder / Cry A Blue Tear / Harlem’s Disciples) / Along Came Betty / Blues March / Come Rain Or Come Shine</p>
        <p>Location: | Hackensack</p>
        <p>Producer: | Alfred Lion</p>
        <p>Liner Notes: | Leonard Feather</p>
        """
        class Response:
            text = html
            def raise_for_status(self): pass
        class Session:
            def get(self, url, timeout=45): return Response()
        album = {
            "tracks": ["Moanin'", "Are You Real", "Along Came Betty", "The Drum Thunder Suite", "Blues March", "Come Rain or Come Shine"],
            "track_title_aliases": {"The Drum Thunder Suite": ["The Drum Miniature Suite"]},
        }
        result = fetch_rvg_session(Session(), "https://rudyvangelder.info/session/test", album)
        self.assertEqual(result["date"], "1958-10-30")
        self.assertEqual(result["label"], "Blue Note")
        self.assertEqual(result["catalog_number"], "4003")
        self.assertEqual(result["location"], "Hackensack, New Jersey")
        self.assertEqual(len(result["personnel"]), 5)
        self.assertEqual(len(result["track_titles"]), 6)
        self.assertEqual(result["match_status"], "verified")

    def test_moanin_primary_rvg_source_survives_unavailable_jazzdisco_corroboration(self):
        html = """
        <p>Date: | Thursday, October 30, 1958</p>
        <p>Label/Number: | Blue Note 4003</p>
        <p>Personnel: | Art Blakey (d) Lee Morgan (tp) Benny Golson (ts) Bobby Timmons (p) Jymie Merritt (b)</p>
        <p>Tracks: | Are You Real / Moanin’ / The Drum Miniature Suite: (Drum Thunder / Cry A Blue Tear / Harlem’s Disciples) / Along Came Betty / Blues March / Come Rain Or Come Shine</p>
        <p>Location: | Hackensack</p>
        <p>Producer: | Alfred Lion</p>
        <p>Liner Notes: | Leonard Feather</p>
        """
        class Response:
            text = html
            def raise_for_status(self): pass
        class Session:
            calls = 0
            def get(self, url, timeout=45):
                self.calls += 1
                if self.calls > 1:
                    raise RuntimeError("Jazzdisco temporarily unavailable")
                return Response()
        album = {
            "tracks": ["Moanin'", "Are You Real", "Along Came Betty", "The Drum Thunder Suite", "Blues March", "Come Rain or Come Shine"],
            "track_title_aliases": {"The Drum Thunder Suite": ["The Drum Miniature Suite"]},
            "corroborating_sources": [{"source_id": "jazzdisco", "url": "https://example.test/jazzdisco"}],
        }
        result = fetch_rvg_session(Session(), "https://example.test/rvg", album)
        self.assertEqual(result["date"], "1958-10-30")
        self.assertIsNone(result["corroboration"])
        self.assertIn("temporarily unavailable", result["corroboration_error"])


    def test_same_source_locator_is_scoped_per_session_group(self):
        base = "Legacy Edition; Key to recordings B/C and Musicians"
        march = session_locator_for_group({
            "locator": base, "date": "1959-03-02",
            "track_titles": ["So What", "Freddie Freeloader", "Blue in Green"],
        })
        april = session_locator_for_group({
            "locator": base, "date": "1959-04-22",
            "track_titles": ["All Blues", "Flamenco Sketches"],
        })
        self.assertNotEqual(march, april)
        self.assertIn("1959-03-02", march)
        self.assertIn("All Blues", april)

    def test_kind_of_blue_personnel_exceptions_apply_per_track(self):
        evans = {"applicability": 'except on "Freddie Freeloader" and live version of "So What"'}
        kelly = {"applicability": 'on "Freddie Freeloader" and live version of "So What"'}
        adderley = {"applicability": 'except on "Blue in Green" and live version of "So What"'}
        self.assertFalse(applies_to_track(evans, "Freddie Freeloader"))
        self.assertTrue(applies_to_track(evans, "Blue in Green"))
        self.assertTrue(applies_to_track(kelly, "Freddie Freeloader"))
        self.assertFalse(applies_to_track(kelly, "All Blues"))
        self.assertFalse(applies_to_track(adderley, "Blue in Green"))
        self.assertTrue(applies_to_track(adderley, "All Blues"))
        self.assertTrue(applies_to_track(evans, "So What"))
        self.assertFalse(applies_to_track(kelly, "So What"))


if __name__ == "__main__":
    unittest.main()
