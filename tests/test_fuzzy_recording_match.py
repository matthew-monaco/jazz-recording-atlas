import unittest
from scripts.fuzzy_recording_match import score_pair, candidate_pairs, performance_conflict


class FuzzyRecordingMatchTests(unittest.TestCase):
    def rec(self, id, title, duration=180000, artist="Thelonious Monk", **extra):
        return {"id": id, "title": title, "duration_ms": duration, "artists": [artist], **extra}

    def test_cross_catalogue_typo_and_duration_drift_is_found(self):
        pairs = candidate_pairs(
            [self.rec("mb", "Round Midnight", 180000)],
            [self.rec("dg", "'Round Midnite", 183000)],
        )
        self.assertEqual(len(pairs), 1)
        self.assertIn(pairs[0]["classification"], {"review_candidate", "high_confidence_candidate"})
        self.assertFalse(pairs[0]["mergeEligible"])
        self.assertIn("fuzzy_title", pairs[0]["evidence"])

    def test_artist_credit_order_variant_is_matched(self):
        result = score_pair(self.rec("a", "Blue Monk", artist="Thelonious Monk"),
                            self.rec("b", "Blue Monk", artist="Monk, Thelonious"))
        self.assertGreaterEqual(result["artistSimilarity"], 0.9)

    def test_different_takes_are_excluded(self):
        a = self.rec("a", "Blue Monk (Take 1)")
        b = self.rec("b", "Blue Monk (Take 2)")
        self.assertEqual(performance_conflict(a, b), "different_explicit_take_numbers")
        self.assertEqual(score_pair(a, b)["classification"], "excluded_performance_conflict")

    def test_mono_stereo_are_excluded(self):
        self.assertIsNotNone(performance_conflict(self.rec("a", "Blue Monk (Mono)"),
                                                  self.rec("b", "Blue Monk (Stereo)")))

    def test_missing_duration_requires_very_strong_title_and_artist(self):
        result = score_pair(self.rec("a", "Blue Monk", None),
                            self.rec("b", "Blue Monk", None))
        self.assertEqual(result["classification"], "review_candidate_missing_duration")

    def test_distant_durations_are_not_candidates(self):
        result = score_pair(self.rec("a", "Blue Monk", 180000),
                            self.rec("b", "Blue Monk", 210000))
        self.assertEqual(result["classification"], "not_candidate")

    def test_incompatible_known_recording_dates_are_excluded(self):
        result = score_pair(
            self.rec("a", "Blue Monk", recordingDate={"value": "1958-05-01"}),
            self.rec("b", "Blue Monk", recordingDate={"value": "1958-06-14"}),
        )
        self.assertEqual(result["classification"], "excluded_performance_conflict")
        self.assertEqual(result["exclusionReason"], "incompatible_known_recording_dates")


if __name__ == "__main__":
    unittest.main()
