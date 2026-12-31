"""Tests conservative duplicate-candidate generation, including take-aware matching and review-only behavior."""

import unittest
from scripts.audit_duplicate_candidates import build_report, candidate_pairs

class DuplicateCandidateTests(unittest.TestCase):
    def record(self, id, title, duration, year, artist="Louis Armstrong", ids=None, **extra):
        return {"id":id,"title":title,"durationSeconds":duration,
                "earliestReleaseDate":{"value":year} if year else {},
                "artistCredits":[{"name":artist}],
                "externalIdentifiers":ids or [], **extra}

    def test_fuzzy_title_and_artist_spelling_variants_are_review_candidates(self):
        records = [
            self.record("a", "Zat You Santa Claus?", 169, "2003", artist="Louis Armstrong"),
            self.record("b", "Zat You Santa Clause", 170, "2003", artist="Louis Armstrng"),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "fuzzy_review_candidate")
        self.assertIn("fuzzy_title_similarity", pairs[0]["evidence"])
        self.assertIn("artist_name_similarity", pairs[0]["evidence"])
        self.assertFalse(pairs[0]["mergeEligible"])

    def test_fuzzy_candidates_include_explainable_title_and_artist_comparisons(self):
        records = [
            self.record("a", "Zat You Santa Claus?", 169, "2003", artist="Louis Armstrong"),
            self.record("b", "Zat You Santa Clause", 170, "2003", artist="Louis Armstrng"),
        ]
        pair = candidate_pairs(records)[0]
        self.assertEqual(pair["titleVariants"], {
            "a": "Zat You Santa Claus?", "b": "Zat You Santa Clause"
        })
        self.assertEqual(pair["bestArtistNameMatch"]["left"], "Louis Armstrong")
        self.assertEqual(pair["bestArtistNameMatch"]["right"], "Louis Armstrng")
        self.assertGreaterEqual(pair["bestArtistNameMatch"]["similarity"], 0.88)

    def test_artist_credit_word_order_variant_is_recognized(self):
        records = [
            self.record("a", "Blue Bossa", 300, "1963", artist="Thelonious Monk"),
            self.record("b", "Blue Bossa (Remastered)", 301, "1963", artist="Monk, Thelonious"),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "fuzzy_review_candidate")

    def test_fuzzy_candidates_hold_unpaired_take_marker_for_review(self):
        records = [
            self.record("a", "Blue Bossa", 300, "1963", artist="Kenny Dorham"),
            self.record("b", "Blue Bossa (Take 2)", 301, "1963", artist="Kenny Dorham"),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "fuzzy_review_candidate")
        self.assertIn("performance_qualifier_metadata_incomplete", pairs[0]["evidence"])

    def test_fuzzy_candidates_reject_initial_only_artist_credits(self):
        records = [
            self.record("a", "Blue Bossa", 300, "1963", artist="J"),
            self.record("b", "Blue Bossa (Remastered)", 301, "1963", artist="J"),
        ]
        self.assertEqual(candidate_pairs(records), [])

    def test_fuzzy_candidates_match_diacritic_and_punctuation_variants(self):
        records = [
            self.record("a", "Trouble", 240, "2008", artist="José James"),
            self.record("b", "Troubble", 241, "2008", artist="Jose James"),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "fuzzy_review_candidate")

    def test_fuzzy_candidates_require_close_duration(self):
        records = [
            self.record("a", "Zat You Santa Claus?", 169, "2003", artist="Louis Armstrong"),
            self.record("b", "Zat You Santa Clause", 190, "2003", artist="Louis Armstrng"),
        ]
        self.assertEqual(candidate_pairs(records), [])

    def test_shared_release_track_position_can_surface_missing_duration_pair(self):
        appearance = {
            "releaseId": "release-1", "discNumber": 1,
            "trackNumber": 4, "trackTitle": "Blue Bossa",
        }
        left = self.record("a", "Blue Bossa", None, "1963",
                           releaseAppearances=[appearance])
        right = self.record("b", "Blue Bossa", None, "1963",
                            releaseAppearances=[appearance])
        pairs = candidate_pairs([left, right])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["matchClassification"], "review_candidate_missing_duration")
        self.assertIn("same_release_track_position", pairs[0]["evidence"])
        self.assertIsNone(pairs[0]["durationDifferenceSeconds"])
        self.assertFalse(pairs[0]["mergeEligible"])

    def test_different_release_track_positions_are_not_identity_evidence(self):
        left = self.record(
            "a", "Blue Bossa", None, "1963",
            releaseAppearances=[{"releaseId": "release-1", "trackNumber": 4}],
        )
        right = self.record(
            "b", "Blue Bossa", None, "1963",
            releaseAppearances=[{"releaseId": "release-1", "trackNumber": 5}],
        )
        self.assertEqual(candidate_pairs([left, right]), [])


    def test_fuzzy_candidates_hold_mono_stereo_mix_variants_for_review(self):
        records = [
            self.record("a", "Blue Bossa (Mono)", 300, "1963", artist="Kenny Dorham"),
            self.record("b", "Blue Bossa (Stereo)", 301, "1963", artist="Kenny Dorham"),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "fuzzy_review_candidate")
        self.assertIn("mono_stereo_mix_difference", pairs[0]["evidence"])

    def test_fuzzy_candidates_reject_vocal_instrumental_variants(self):
        records = [
            self.record("a", "Autumn Leaves (Vocal)", 240, "1958", artist="Cannonball Adderley"),
            self.record("b", "Autumn Leaves (Instrumental)", 241, "1958", artist="Cannonball Adderley"),
        ]
        self.assertEqual(candidate_pairs(records), [])

    def test_fuzzy_candidates_hold_original_and_remix_variants_for_review(self):
        records = [
            self.record("a", "Song", 180, "1980", artist="Miles Davis"),
            self.record("b", "Song (Radio Edit Remix)", 181, "1980", artist="Miles Davis"),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "fuzzy_review_candidate")
        self.assertFalse(pairs[0]["mergeEligible"])


    def test_fuzzy_candidates_surface_non_overlapping_recording_dates_for_review(self):
        records = [
            self.record("a", "Zat You Santa Claus?", 169, "2003", artist="Louis Armstrong",
                        recordingDate={"value": "1958-05-01", "precision": "day"}),
            self.record("b", "Zat You Santa Clause", 170, "2003", artist="Louis Armstrng",
                        recordingDate={"value": "1958-06-14", "precision": "day"}),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertTrue(pairs[0]["recordingDateConflict"])
        self.assertFalse(pairs[0]["mergeEligible"])

    def test_fuzzy_candidates_allow_year_precision_within_same_year(self):
        records = [
            self.record("a", "Zat You Santa Claus?", 169, "2003", artist="Louis Armstrong",
                        recordingDate={"value": "1958", "precision": "year"}),
            self.record("b", "Zat You Santa Clause", 170, "2003", artist="Louis Armstrng",
                        recordingDate={"value": "1958-06-14", "precision": "day"}),
        ]
        self.assertEqual(len(candidate_pairs(records)), 1)

    def test_exact_title_candidates_surface_non_overlapping_sessions_for_review(self):
        records = [
            self.record("a", "Blue Bossa", 300, "1963", artist="Kenny Dorham",
                        recordingDate={"value": "1963-01-01", "precision": "day"}),
            self.record("b", "Blue Bossa", 301, "1963", artist="Kenny Dorham",
                        recordingDate={"value": "1964-01-01", "precision": "day"}),
        ]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "review_candidate")
        self.assertTrue(pairs[0]["recordingDateConflict"])
        report = build_report(records)
        self.assertIsNone(report["pairs"][0]["suggestedCanonicalId"])

    def test_partial_recording_dates_are_compatible_at_supplied_precision(self):
        left = {"recordingDate": {"value": "1958", "precision": "year"}}
        right = {"recordingDate": {"value": "1958-06-14", "precision": "day"}}
        from scripts.audit_duplicate_candidates import recording_dates_compatible
        self.assertTrue(recording_dates_compatible(left, right))

    def test_conflicting_partial_recording_dates_are_incompatible(self):
        left = {"recordingDate": {"value": "1958-05", "precision": "month"}}
        right = {"recordingDate": {"value": "1958-06-14", "precision": "day"}}
        from scripts.audit_duplicate_candidates import recording_dates_compatible
        self.assertFalse(recording_dates_compatible(left, right))


    def test_candidates_require_artist_and_close_duration(self):
        records=[self.record("a","Zat You Santa Claus?",169,"2003"),
                 self.record("b","Zat You Santa Claus",170,"1999"),
                 self.record("c","Zat You Santa Claus",190,"1990"),
                 self.record("d","Zat You Santa Claus",169,"2001","Bing Crosby")]
        pairs=candidate_pairs(records)
        self.assertEqual(len(pairs),1)
        self.assertEqual(set(pairs[0]["recordingIds"]),{"a","b"})
        self.assertEqual(pairs[0]["classification"],"likely_duplicate")
        self.assertFalse(pairs[0]["mergeEligible"])

    def test_explicit_different_takes_are_never_candidates(self):
        records=[self.record("a","Song (Take 1)",180,"1950"),
                 self.record("b","Song (Take 2)",180,"1950")]
        self.assertEqual(candidate_pairs(records),[])

    def test_unmarked_and_explicit_take_are_held_for_review_not_merge(self):
        records=[self.record("a","Song",180,"1950"),
                 self.record("b","Song (Alternate Take)",180,"1950")]
        pairs = candidate_pairs(records)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["classification"], "fuzzy_review_candidate")
        self.assertFalse(pairs[0]["mergeEligible"])

    def test_isrc_with_title_artist_and_duration_is_high_confidence(self):
        ids=[{"namespace":"isrc","value":"USAAA0000001"}]
        records=[self.record("a","Blue Bossa",300,"1963",ids=ids),
                 self.record("b","Blue Bossa",301,"1964",ids=ids)]
        pair=candidate_pairs(records)[0]
        self.assertEqual(pair["classification"],"high_confidence_duplicate")
        self.assertTrue(pair["mergeEligible"])

    def test_partial_session_dates_are_compared_at_their_precision(self):
        ids=[{"namespace":"isrc","value":"USAAA0000003"}]
        records=[
            self.record("a","Blue Bossa",300,"1963",ids=ids,recordingDate={"value":"1958","precision":"year"}),
            self.record("b","Blue Bossa",301,"1964",ids=ids,recordingDate={"value":"1958-06-14","precision":"day"}),
        ]
        self.assertEqual(candidate_pairs(records)[0]["classification"],"high_confidence_duplicate")

    def test_different_partial_session_dates_still_block_auto_merge(self):
        ids=[{"namespace":"isrc","value":"USAAA0000004"}]
        records=[
            self.record("a","Blue Bossa",300,"1963",ids=ids,recordingDate={"value":"1958-05","precision":"month"}),
            self.record("b","Blue Bossa",301,"1964",ids=ids,recordingDate={"value":"1958-06-14","precision":"day"}),
        ]
        self.assertEqual(candidate_pairs(records)[0]["classification"],"strong_identifier_candidate")

    def test_conflicting_recording_session_dates_prevent_auto_merge(self):
        ids=[{"namespace":"isrc","value":"USAAA0000002"}]
        records=[
            self.record("a","Blue Bossa",300,"1963",ids=ids,recordingDate={"value":"1958-01-01"}),
            self.record("b","Blue Bossa",301,"1964",ids=ids,recordingDate={"value":"1958-01-02"}),
        ]
        pair=candidate_pairs(records)[0]
        self.assertEqual(pair["classification"],"strong_identifier_candidate")
        self.assertFalse(pair["mergeEligible"])

    def test_shared_recording_identifier_is_strong_candidate(self):
        x=[{"namespace":"musicbrainz-recording","value":"mbid-1"}]
        records=[self.record("a","Song A",None,None,ids=x),
                 self.record("b","Song (alternate spelling)",None,None,ids=x)]
        pair=candidate_pairs(records)[0]
        self.assertEqual(pair["classification"],"strong_identifier_candidate")
        self.assertFalse(pair["mergeEligible"])

    def test_isrc_alone_is_not_auto_merge_eligible(self):
        x=[{"namespace":"isrc","value":"USAAA0000001"}]
        records=[self.record("a","Song A",180,"1950",ids=x),
                 self.record("b","Song B",180,"1951",ids=x)]
        pair=candidate_pairs(records)[0]
        self.assertEqual(pair["classification"],"strong_identifier_candidate")
        self.assertFalse(pair["mergeEligible"])

    def test_earliest_release_is_suggested_for_pair_only(self):
        records=[self.record("later","Song",169,"2003"),
                 self.record("earlier","Song",170,"1953")]
        report=build_report(records)
        self.assertEqual(report["pairs"][0]["suggestedCanonicalId"],"earlier")
        self.assertEqual(report["automaticMergesPerformed"],0)

    def test_missing_dates_do_not_invent_canonical(self):
        records=[self.record("a","Song",100,None),self.record("b","Song",101,None)]
        self.assertIsNone(build_report(records)["pairs"][0]["suggestedCanonicalId"])

    def test_pairwise_not_transitive_clusters(self):
        a=self.record("a","Song",180,"1950",artist="Thelonious Monk")
        b=self.record("b","Song",181,"1951",artist="Thelonious Monk")
        c=self.record("c","Song",182,"1952",artist="Kenny Dorham")
        b["artistCredits"].append({"name":"Kenny Dorham"})
        records=[a,b,c]
        pairs=candidate_pairs(records)
        self.assertEqual({tuple(p["recordingIds"]) for p in pairs},
                         {("a","b"),("b","c")})


    def test_review_members_include_source_and_release_evidence(self):
        records = [
            self.record(
                "a", "Blue Bossa", 300, "1963",
                credits=[{
                    "personId": "p1", "name": "Kenny Dorham",
                    "creditType": "performer", "instruments": ["trumpet"],
                    "sourceStatus": "candidate",
                    "sourceEvidence": [{"source": "Discogs", "status": "candidate"}],
                }],
                provenance=["MusicBrainz", "Discogs"],
                releaseAppearances=[{
                    "releaseId": "rel-1", "title": "Blue Bossa",
                    "date": "1963", "label": "Blue Note", "catalogNumber": "BLP 4112",
                    "format": "LP", "country": "US", "discNumber": 1,
                    "trackNumber": 1, "trackTitle": "Blue Bossa",
                }],
            ),
            self.record(
                "b", "Blue Bossa", 301, "1964",
                credits=[], provenance=["MusicBrainz"], releaseAppearances=[],
            ),
        ]
        member = build_report(records)["pairs"][0]["members"][0]
        self.assertEqual(member["provenance"], ["MusicBrainz", "Discogs"])
        self.assertEqual(member["performerCredits"][0]["name"], "Kenny Dorham")
        self.assertEqual(member["performerCredits"][0]["sourceEvidence"][0]["source"], "Discogs")
        self.assertEqual(member["releaseAppearances"][0]["catalogNumber"], "BLP 4112")

if __name__=="__main__": unittest.main()
