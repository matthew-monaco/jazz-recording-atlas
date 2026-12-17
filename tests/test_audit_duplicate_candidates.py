import unittest
from scripts.audit_duplicate_candidates import build_report, candidate_pairs

class DuplicateCandidateTests(unittest.TestCase):
    def record(self, id, title, duration, year, artist="Louis Armstrong", ids=None):
        return {"id":id,"title":title,"durationSeconds":duration,
                "earliestReleaseDate":{"value":year},
                "artistCredits":[{"name":artist}],
                "externalIdentifiers":ids or []}

    def test_candidates_require_artist_and_close_duration(self):
        records=[self.record("a","Zat You Santa Claus?",169,"2003"),
                 self.record("b","’Zat You Santa Claus",170,"1999"),
                 self.record("c","Zat You Santa Claus",190,"1990"),
                 self.record("d","Zat You Santa Claus",169,"2001","Bing Crosby")]
        pairs=candidate_pairs(records)
        self.assertEqual(len(pairs),1)
        self.assertEqual(set(pairs[0]["recordingIds"]),{"a","b"})

    def test_shared_recording_identifier_is_strong_evidence(self):
        x=[{"namespace":"musicbrainz-recording","value":"mbid-1"}]
        records=[self.record("a","Song A",None,None,ids=x),
                 self.record("b","Song (alternate spelling)",None,None,ids=x)]
        self.assertEqual(candidate_pairs(records)[0]["evidence"],["shared_musicbrainz-recording_identifier"])

    def test_earliest_release_is_suggested_canonical_but_never_merged(self):
        records=[self.record("later","Zat You Santa Claus",169,"2003"),
                 self.record("earlier","'Zat You Santa Claus",170,"1953")]
        report=build_report(records)
        cluster=report["clusters"][0]
        self.assertEqual(cluster["suggestedCanonicalId"],"earlier")
        self.assertEqual(report["automaticMergesPerformed"],0)

    def test_missing_dates_do_not_invent_canonical(self):
        records=[self.record("a","Song",100,None),self.record("b","Song",101,None)]
        self.assertIsNone(build_report(records)["clusters"][0]["suggestedCanonicalId"])

if __name__=="__main__": unittest.main()
