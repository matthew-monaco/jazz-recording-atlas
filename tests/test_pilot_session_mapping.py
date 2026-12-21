import unittest

from scripts.enrich_pilot_hierarchical import (
    applies_to_track,
    personnel_section_groups,
    recording_section_groups,
)


class TestPilotSessionMapping(unittest.TestCase):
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
