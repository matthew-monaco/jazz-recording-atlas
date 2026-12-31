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

    def test_jazz_leader_credit_matches_ensemble_extension(self):
        result = score_pair(
            self.rec("a", "Blue Monk", artist="Thelonious Monk"),
            self.rec("b", "Blue Monk", artist="Thelonious Monk Quintet"),
        )
        self.assertGreaterEqual(result["artistSimilarity"], 0.9)

    def test_single_shared_surname_is_not_enough_artist_evidence(self):
        result = score_pair(
            self.rec("a", "Blue Monk", artist="Thelonious Monk"),
            self.rec("b", "Blue Monk", artist="Charlie Monk"),
        )
        self.assertLess(result["artistSimilarity"], 0.82)

    def test_generic_placeholder_artist_words_are_not_identity_evidence(self):
        result = score_pair(
            self.rec("a", "Blue Monk", artist="Artist A"),
            self.rec("b", "Blue Monk", artist="Artist C"),
        )
        self.assertEqual(result["artistSimilarity"], 0.0)
        self.assertEqual(result["classification"], "not_candidate")

    def test_different_takes_are_excluded(self):
        a = self.rec("a", "Blue Monk (Take 1)")
        b = self.rec("b", "Blue Monk (Take 2)")
        self.assertEqual(performance_conflict(a, b), "different_explicit_take_numbers")
        self.assertEqual(score_pair(a, b)["classification"], "excluded_performance_conflict")

    def test_mono_stereo_is_reviewed_as_a_mix_difference(self):
        result = score_pair(self.rec("a", "Blue Monk (Mono)"),
                            self.rec("b", "Blue Monk (Stereo)"))
        self.assertEqual(result["classification"], "review_candidate")
        self.assertIn("mono_stereo_mix_difference", result["evidence"])

    def test_missing_duration_requires_very_strong_title_and_artist(self):
        result = score_pair(self.rec("a", "Blue Monk", None),
                            self.rec("b", "Blue Monk", None))
        self.assertEqual(result["classification"], "review_candidate_missing_duration")

    def test_distant_durations_are_not_candidates(self):
        result = score_pair(self.rec("a", "Blue Monk", 180000),
                            self.rec("b", "Blue Monk", 211000))
        self.assertEqual(result["classification"], "not_candidate")

    def test_incompatible_known_recording_dates_are_excluded(self):
        result = score_pair(
            self.rec("a", "Blue Monk", recordingDate={"value": "1958-05-01"}),
            self.rec("b", "Blue Monk", recordingDate={"value": "1958-06-14"}),
        )
        self.assertEqual(result["classification"], "review_candidate")
        self.assertIn("recording_date_conflict_requires_source_review", result["evidence"])

    def test_album_artist_fallback_requires_near_exact_evidence(self):
        left = self.rec("a", "Blue Monk", artist="Thelonious Monk", artist_credit_scope="release_fallback")
        right = self.rec("b", "Blue Monke", artist="Thelonious Monk", artist_credit_scope="release_fallback")
        self.assertEqual(score_pair(left, right)["classification"], "not_candidate")

    def test_remaster_annotation_does_not_change_recording_identity(self):
        result = score_pair(self.rec("a", "Blue Monk"),
                            self.rec("b", "Blue Monk (2002 Remastered)"))
        self.assertEqual(result["classification"], "high_confidence_candidate")

    def test_take_suffix_and_leading_article_are_normalized(self):
        result = score_pair(
            self.rec("a", "The Nearness of You"),
            self.rec("b", "Nearness of You - Take 1"),
        )
        self.assertEqual(result["classification"], "review_candidate")

    def test_parenthetical_subtitle_is_not_discarded(self):
        result = score_pair(self.rec("a", "Blue Monk (Live at the Five Spot)"),
                            self.rec("b", "Blue Monk (Studio)"))
        self.assertEqual(result["classification"], "excluded_performance_conflict")

    def test_arbitrary_parenthetical_text_is_preserved(self):
        result = score_pair(
            self.rec("a", "I Love You (And Don't You Forget It)"),
            self.rec("b", "I Love You"),
        )
        self.assertEqual(result["classification"], "not_candidate")

    def test_large_duration_drift_is_review_only_when_identity_text_is_strong(self):
        result = score_pair(
            self.rec("a", "Blue Monk", 180000),
            self.rec("b", "Blue Monk", 195000),
        )
        self.assertEqual(result["classification"], "review_candidate_duration_variant")

    def test_duration_tolerance_is_capped_for_long_tracks(self):
        left, right = self.rec("a", "A Love Supreme", 1_200_000), self.rec("b", "A Love Supreme", 1_210_000)
        result = score_pair(left, right)
        self.assertEqual(result["durationToleranceMs"], 10000)
        self.assertEqual(result["classification"], "high_confidence_candidate")


if __name__ == "__main__":
    unittest.main()
