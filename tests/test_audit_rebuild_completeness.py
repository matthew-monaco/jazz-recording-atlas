import unittest

from scripts.audit_rebuild_completeness import missing_requirements


def base_report():
    return {
        "album": {"title": "Blue Note", "artist": "Example"},
        "tracks": [{
            "title": "A Song", "artist": "Example", "primary_release_title": "Blue Note",
            "earliest_release_year": "1960", "duration_ms": 180000,
            "composer": [{"name": "Composer", "life_dates": "1900-1970"}],
            "lyricist": [], "lyricist_status": "instrumental",
            "personnel": [{"name": "Player", "life_dates": "1920-1990", "instruments": ["trumpet"]}],
        }],
    }


class CompletenessAuditTests(unittest.TestCase):
    def test_complete_track_does_not_require_spotify_or_recording_date(self):
        self.assertEqual(missing_requirements(base_report()), [])

    def test_unknown_lyricist_is_a_missing_requirement(self):
        report = base_report()
        report["tracks"][0]["lyricist_status"] = "unknown"
        missing = missing_requirements(report)
        self.assertIn("lyricist_status", [x["field"] for x in missing])

    def test_missing_one_person_date_is_counted_individually(self):
        report = base_report()
        report["tracks"][0]["personnel"][0].pop("life_dates")
        missing = missing_requirements(report)
        self.assertEqual([x["field"] for x in missing], ["personnel_life_dates"])

    def test_uncredited_bonus_take_still_requires_track_personnel(self):
        report = base_report()
        track = report["tracks"][0]
        track.update({"is_bonus":True,"variant":"alternate take",
                      "personnel":[],"personnel_status":"not_separately_credited"})
        missing = missing_requirements(report)
        self.assertIn("personnel", [x["field"] for x in missing])

    def test_personnel_instrument_is_a_separate_requirement(self):
        report = base_report()
        report["tracks"][0]["personnel"][0]["instruments"] = []
        missing = missing_requirements(report)
        self.assertIn("personnel_instrument", [x["field"] for x in missing])


if __name__ == "__main__":
    unittest.main()
