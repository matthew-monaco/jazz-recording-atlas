import unittest

from scripts.spotify_public_match import select_public_candidate


class SpotifyPublicMatcherTests(unittest.TestCase):
    def test_rvg_suffix_normalizes_but_live_variant_does_not(self):
        track={"title":"Totem Pole - Rudy Van Gelder Edition / Remastered 1999",
               "artist":"Lee Morgan","artist_credits":[{"name":"Lee Morgan"}],
               "duration_ms":614946,"isrcs":[]}
        candidate={"id":"A"*22,"name":"Totem Pole","artists":[{"name":"Lee Morgan"}],
                   "duration_ms":622000}
        self.assertEqual(select_public_candidate(track,[candidate])[0],"A"*22)
        live={**candidate,"name":"Totem Pole (Live)"}
        self.assertIsNone(select_public_candidate(track,[live])[0])

    def test_isrc_must_be_exposed_before_public_search_can_auto_match(self):
        track={"title":"Totem Pole","artist":"Lee Morgan",
               "artist_credits":[{"name":"Lee Morgan"}],"duration_ms":614946,
               "isrcs":["USFI86500001"]}
        candidate={"id":"B"*22,"name":"Totem Pole","artists":[{"name":"Lee Morgan"}],
                   "duration_ms":614946}
        track_id,status,note=select_public_candidate(track,[candidate])
        self.assertIsNone(track_id)
        self.assertEqual(status,"needs_review")
        self.assertIn("matching ISRC",note)
        candidate["external_ids"]={"isrc":"USFI86500001"}
        self.assertEqual(select_public_candidate(track,[candidate])[0],"B"*22)

    def test_multiple_strict_public_candidates_are_ambiguous(self):
        track={"title":"Pursuance","artist":"John Coltrane",
               "artist_credits":[{"name":"John Coltrane"}],"duration_ms":641000,"isrcs":[]}
        candidates=[
            {"id":"C"*22,"name":"Pursuance","artists":[{"name":"John Coltrane"}],"duration_ms":641000},
            {"id":"D"*22,"name":"Pursuance","artists":[{"name":"John Coltrane"}],"duration_ms":642000},
        ]
        track_id,status,_=select_public_candidate(track,candidates)
        self.assertIsNone(track_id)
        self.assertEqual(status,"needs_review")


if __name__ == "__main__":
    unittest.main()
