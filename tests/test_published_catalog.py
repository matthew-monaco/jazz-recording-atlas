import json
import re
import unittest
from pathlib import Path


CATALOG_PATH = Path(__file__).resolve().parents[1] / "src" / "atlas-catalog.json"


class PublishedCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        cls.album = next(album for album in cls.catalog["albums"] if album["id"] == "kind-of-blue")
        cls.recordings = {item["id"]: item for item in cls.catalog["recordings"]}

    def test_kind_of_blue_publishes_original_programme_and_expanded_tracks(self):
        self.assertEqual(self.album["title"], "Kind of Blue")
        self.assertEqual(self.album["originalReleaseYear"], "1959")
        self.assertEqual(self.album["originalTrackCount"], 5)
        self.assertEqual(len(self.album["tracklist"]), 21)
        self.assertEqual(len({x["recordingId"] for x in self.album["tracklist"]}), 21)

    def test_every_published_track_has_required_metadata_and_optional_unique_spotify_ids(self):
        spotify_ids = []
        for recording in self.recordings.values():
            self.assertTrue(recording["title"])
            self.assertTrue(recording["artist"])
            self.assertTrue(recording["primaryReleaseTitle"])
            self.assertRegex(recording["earliestReleaseYear"], r"^\d{4}$")
            if recording.get("composerStatus") == "not_a_composition" and recording.get("composerNote"):
                self.assertEqual(recording["composer"], [])
            else:
                self.assertTrue(recording["composer"])
            self.assertGreater(recording["durationMs"], 0)
            self.assertTrue(recording["personnel"])
            spotify_id = recording.get("spotifyTrackId") or ""
            if spotify_id:
                self.assertRegex(spotify_id, r"^[A-Za-z0-9]{22}$")
                spotify_ids.append(spotify_id)
            for role in ("composer", "lyricist", "personnel"):
                people = recording.get(role) or []
                if isinstance(people, list):
                    for person in people:
                        if person["name"].casefold() not in {"traditional", "anonymous", "unknown", "not found yet"}:
                            self.assertTrue(person.get("lifeDates"), (recording["title"], role, person["name"]))
                            if role == "personnel":
                                self.assertTrue(person.get("instruments"), (recording["title"], person["name"]))
        self.assertEqual(len(spotify_ids), len(set(spotify_ids)))

    def test_amazing_bud_powell_uses_original_1952_eight_track_lp(self):
        album = next(x for x in self.catalog["albums"] if x["id"] == "bud-powell-amazing-bud-powell")
        self.assertEqual(album["title"], "The Amazing Bud Powell")
        self.assertEqual(album["originalReleaseYear"], "1952")
        self.assertEqual(album["originalTrackCount"], 8)
        self.assertEqual(len(album["tracklist"]), 8)
        self.assertTrue(all(not x["isBonus"] for x in album["tracklist"]))

    def test_sidewinder_uses_1964_original_programme_and_one_later_bonus_take(self):
        album = next(x for x in self.catalog["albums"] if x["id"] == "the-sidewinder")
        self.assertEqual(album["originalReleaseYear"], "1964")
        self.assertEqual(album["originalTrackCount"], 5)
        self.assertEqual(len(album["tracklist"]), 6)
        self.assertTrue(all(not x["isBonus"] for x in album["tracklist"][:5]))
        self.assertTrue(album["tracklist"][5]["isBonus"])

    def test_brilliant_corners_uses_1957_original_five_track_programme(self):
        album = next(x for x in self.catalog["albums"] if x["id"] == "thelonious-monk-brilliant-corners")
        self.assertEqual(album["originalReleaseYear"], "1957")
        self.assertEqual(album["originalTrackCount"], 5)
        self.assertEqual(len(album["tracklist"]), 5)
        self.assertTrue(all(not x["isBonus"] for x in album["tracklist"]))

    def test_waltz_for_debby_uses_1962_six_track_original_programme(self):
        album = next(x for x in self.catalog["albums"] if x["id"] == "waltz-for-debby")
        self.assertEqual(album["originalReleaseId"], "ec2c6ebc-7ef7-45e9-9a50-d59854daa88c")
        self.assertEqual(album["originalReleaseYear"], "1962")
        self.assertEqual(album["originalTrackCount"], 6)
        self.assertEqual(len(album["tracklist"]), 6)
        self.assertTrue(all(not x["isBonus"] for x in album["tracklist"]))

    def test_birth_of_the_cool_uses_1957_original_programme_and_later_bonus_tracks(self):
        album = next(x for x in self.catalog["albums"] if x["id"] == "miles-davis-birth-of-the-cool")
        self.assertEqual(album["title"], "Birth of the Cool")
        self.assertEqual(album["originalReleaseYear"], "1957")
        self.assertEqual(album["originalTrackCount"], 11)
        self.assertEqual(len(album["tracklist"]), 25)
        self.assertTrue(all(not x["isBonus"] for x in album["tracklist"][:11]))
        self.assertTrue(all(x["isBonus"] for x in album["tracklist"][11:]))

    def test_earliest_release_is_preserved_for_tracks_first_issued_elsewhere(self):
        expected = {
            "On Green Dolphin Street": ("Jazz Track", "1958"),
            "Fran-Dance": ("Jazz Track", "1958"),
            "Stella by Starlight": ("Jazz Track", "1958"),
            "Love for Sale": ("Black Giants", "1975"),
            "Flamenco Sketches (alternate take)": ("The CBS Years 1955 - 1985", "1988"),
        }
        for title, (album, year) in expected.items():
            track = next(x for x in self.recordings.values() if x["title"] == title)
            self.assertEqual((track["primaryReleaseTitle"], track["earliestReleaseYear"]), (album, year))

    def test_live_so_what_is_distinct_and_alternate_mix_is_not_a_new_track(self):
        titles = [x["title"] for x in self.recordings.values()]
        self.assertIn("So What", titles)
        self.assertTrue(any(title.startswith("So What (Live at Kurhaus") for title in titles))
        self.assertTrue(any(title == "Flamenco Sketches (alternate take)" for title in titles))
        self.assertFalse(any("5.0 mix" in title.casefold() for title in titles))

    def test_no_published_track_has_unassigned_personnel(self):
        for recording in self.recordings.values():
            self.assertNotEqual(recording.get("personnelStatus"), "not_separately_credited")
            self.assertTrue(recording["personnel"])

    def test_catalog_has_no_user_facing_review_status_vocabulary(self):
        forbidden = {"pending", "verified", "reviewstatus", "publicationstatus"}
        for recording in self.recordings.values():
            self.assertFalse(forbidden.intersection(key.casefold() for key in recording.keys()))


if __name__ == "__main__":
    unittest.main()
