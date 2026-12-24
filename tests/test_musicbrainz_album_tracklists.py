import json,tempfile,unittest
from pathlib import Path
from scripts.audit_musicbrainz_album_tracklists import audit_edition,run

class TracklistAuditTests(unittest.TestCase):
 def test_distinguishes_consistent_counts_from_gaps_and_unknown_expectations(self):
  good={"media":[{"position":1,"track_count_reported":2,"tracks":[{"position":1},{"position":2}]}]}
  gap={"media":[{"position":1,"track_count_reported":2,"tracks":[{"position":1},{"position":3}]}]}
  mismatch={"media":[{"position":1,"track_count_reported":3,"tracks":[{"position":1},{"position":2}]}]}
  unknown={"media":[{"position":1,"track_count_reported":None,"tracks":[{"position":1}]}]}
  self.assertEqual(audit_edition(good)["status"],"source_count_and_positions_consistent")
  self.assertEqual(audit_edition(gap)["media"][0]["missing_positions_within_reported_range"],[2])
  self.assertEqual(audit_edition(mismatch)["status"],"tracklist_anomalies")
  self.assertEqual(audit_edition(unknown)["status"],"expected_count_unknown")
  self.assertIn("historical_tracklist_verification",audit_edition(good)["publication_status"])
 def test_family_file_gets_edition_level_diagnostics(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);src=p/"families.jsonl";out=p/"audited.jsonl"
   src.write_text(json.dumps({"review_unit":"album_family","editions":[{"release_mbid":"r1","media":[{"track_count_reported":1,"tracks":[{"position":1}]}]}]})+"\n")
   stats=run(src,out);family=json.loads(out.read_text())
   self.assertEqual(stats["editions_source_consistent"],1)
   self.assertEqual(family["editions"][0]["tracklist_audit"]["status"],"source_count_and_positions_consistent")
   self.assertEqual(family["tracklist_audit"]["publication_status"],"requires_human_historical_tracklist_verification")
if __name__=="__main__":unittest.main()
