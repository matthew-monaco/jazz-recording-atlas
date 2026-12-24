import unittest

from scripts.rebuild_album import apply_credit_overrides, apply_lyricist_status_overrides


class AlbumCreditOverrideTests(unittest.TestCase):
    def test_lyricist_status_overrides_run_independently_of_spotify(self):
        report = {
            "tracks": [
                {"title": "Move", "lyricist": []},
                {"title": "Darn That Dream", "lyricist": [{"name": "Eddie DeLange"}]},
            ],
            "missing": [{"track": "Move", "field": "lyricist_status"}],
        }
        album = {
            "lyricist_status_overrides": {"Move": "instrumental"},
            "lyricist_status_source_url": "https://example.org/credits",
        }
        apply_lyricist_status_overrides(album, report)
        self.assertEqual(report["tracks"][0]["lyricist_status"], "instrumental")
        self.assertEqual(report["tracks"][1]["lyricist_status"], "credited")
        self.assertEqual(report["missing"], [])

    def test_track_specific_composer_and_personnel_replacements(self):
        report = {
            "tracks": [
                {"title": "Boplicity", "composer": [{"name": "Cleo Henry"}], "personnel": []},
                {
                    "title": "Symphony Sid Announces the Band (live)",
                    "composer": [],
                    "personnel": [
                        {"name": "Miles Davis", "instruments": ["trumpet"]},
                        {"name": "Symphony Sid Torin", "instruments": ["other vocals"]},
                    ],
                    "personnel_status": "not_separately_credited",
                    "personnel_note": "Stale unassigned note.",
                },
                {"title": "Darn That Dream", "composer": [], "personnel": [{"name": "Kenny Hagood", "instruments": []}]},
            ],
            "missing": [
                {"track": "Symphony Sid Announces the Band (live)", "field": "composer"},
                {"track": "Symphony Sid Announces the Band (live)", "field": "personnel"},
            ],
        }
        album = {
            "composer_replace_overrides": {
                "Boplicity": [
                    {"name": "Miles Davis", "life_dates": "1926-1991"},
                    {"name": "Gil Evans", "life_dates": "1912-1988"},
                ]
            },
            "composer_note_overrides": {"Boplicity": "Cleo Henry is a documented pseudonym."},
            "personnel_replace_overrides": {
                "Symphony Sid Announces the Band (live)": [
                    {"name": "Symphony Sid Torin", "life_dates": "1909-1984", "instruments": ["spoken word"]}
                ]
            },
            "personnel_instrument_overrides": {"Darn That Dream": {"Kenny Hagood": ["vocals"]}},
            "non_composition_overrides": {
                "Symphony Sid Announces the Band (live)": "Spoken announcement, not a musical composition."
            },
            "composer_source_url": "https://example.org/composers",
            "personnel_source_url": "https://example.org/personnel",
        }
        apply_credit_overrides(album, report)
        boplicity = report["tracks"][0]
        self.assertEqual([p["name"] for p in boplicity["composer"]], ["Miles Davis", "Gil Evans"])
        self.assertIn("pseudonym", boplicity["composer_note"])
        spoken = report["tracks"][1]
        self.assertEqual([p["name"] for p in spoken["personnel"]], ["Symphony Sid Torin"])
        self.assertEqual(spoken["composer_status"], "not_a_composition")
        self.assertEqual(spoken["composer"], [])
        self.assertEqual(spoken["personnel_status"], "credited")
        self.assertNotIn("personnel_note", spoken)
        self.assertEqual(report["tracks"][2]["personnel"][0]["instruments"], ["vocals"])
        self.assertEqual(report["missing"], [])


if __name__ == "__main__":
    unittest.main()
