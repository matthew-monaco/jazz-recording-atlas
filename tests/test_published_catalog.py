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

    def test_every_published_track_has_required_metadata_and_a_unique_spotify_id(self):
        spotify_ids = []
        for recording in self.recordings.values():
            self.assertTrue(recording["title"])
            self.assertTrue(recording["artist"])
            self.assertTrue(recording["primaryReleaseTitle"])
            self.assertRegex(recording["earliestReleaseYear"], r"^\d{4}$")
            self.assertTrue(recording["composer"])
            self.assertGreater(recording["durationMs"], 0)
            if recording.get("personnelStatus") == "not_separately_credited":
                self.assertEqual(recording["personnel"], [])
                self.assertTrue(recording.get("personnelNote"))
            else:
                self.assertTrue(recording["personnel"])
            self.assertRegex(recording["spotifyTrackId"], r"^[A-Za-z0-9]{22}$")
            spotify_ids.append(recording["spotifyTrackId"])
            for role in ("composer", "lyricist", "personnel"):
                people = recording.get(role) or []
                if isinstance(people, list):
                    for person in people:
                        if person["name"].casefold() not in {"traditional", "anonymous", "unknown", "not found yet"}:
                            self.assertTrue(person.get("lifeDates"), (recording["title"], role, person["name"]))
        self.assertEqual(len(spotify_ids), len(set(spotify_ids)))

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

    def test_uncredited_alternate_takes_are_explicitly_labeled(self):
        uncredited=[x for x in self.recordings.values()
                    if x.get("personnelStatus")=="not_separately_credited"]
        self.assertTrue(uncredited)
        for recording in uncredited:
            self.assertEqual(recording["personnel"],[])
            self.assertTrue(recording.get("personnelNote"))
            self.assertIn("deliberately left unassigned",recording["personnelNote"].casefold())

    def test_catalog_has_no_user_facing_review_status_vocabulary(self):
        forbidden = {"pending", "verified", "reviewstatus", "publicationstatus"}
        for recording in self.recordings.values():
            self.assertFalse(forbidden.intersection(key.casefold() for key in recording.keys()))


if __name__ == "__main__":
    unittest.main()
