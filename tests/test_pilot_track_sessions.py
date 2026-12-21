import json
import unittest
from pathlib import Path


class TestPilotTrackSessionResearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.manifest = json.loads((root / "data/pilot-albums.json").read_text(encoding="utf-8"))
        cls.research = json.loads((root / "data/pilot-track-sessions.json").read_text(encoding="utf-8"))

    def test_every_original_program_track_has_exactly_one_session(self):
        expected = {
            (album["album"], title)
            for album in self.manifest["albums"]
            for title in album["tracks"]
        }
        assigned = [
            (album["album"], title)
            for album in self.research["albums"]
            for session in album["sessions"]
            for title in session["tracks"]
        ]
        self.assertEqual(set(assigned), expected)
        self.assertEqual(len(assigned), len(set(assigned)))
        self.assertEqual(len(assigned), 25)

    def test_known_multi_session_dates_are_track_specific(self):
        by_album = {
            album["album"]: {
                title: session["date"]
                for session in album["sessions"]
                for title in session["tracks"]
            }
            for album in self.research["albums"]
        }
        self.assertEqual(by_album["Kind of Blue"]["So What"], "1959-03-02")
        self.assertEqual(by_album["Kind of Blue"]["All Blues"], "1959-04-22")
        self.assertEqual(by_album["Giant Steps"]["Cousin Mary"], "1959-05-04")
        self.assertEqual(by_album["Giant Steps"]["Giant Steps"], "1959-05-05")
        self.assertEqual(by_album["Giant Steps"]["Naima"], "1959-12-02")
        self.assertEqual(by_album["Time Out"]["Three to Get Ready"], "1959-06-25")
        self.assertEqual(by_album["Time Out"]["Take Five"], "1959-07-01")
        self.assertEqual(by_album["Time Out"]["Blue Rondo à la Turk"], "1959-08-18")
        self.assertEqual(by_album["Moanin'"]["Moanin'"], "1958-10-30")

    def test_track_specific_personnel_exceptions_are_preserved(self):
        kob = next(a for a in self.research["albums"] if a["album"] == "Kind of Blue")
        march = next(s for s in kob["sessions"] if s["date"] == "1959-03-02")
        by_name = {p["name"]: p for p in march["personnel"]}
        self.assertEqual(by_name["Wynton Kelly"]["applicability"], "on Freddie Freeloader only")
        self.assertEqual(by_name["Bill Evans"]["applicability"], "except on Freddie Freeloader")
        self.assertEqual(by_name['Julian "Cannonball" Adderley']["applicability"], "except on Blue in Green")


if __name__ == "__main__":
    unittest.main()
