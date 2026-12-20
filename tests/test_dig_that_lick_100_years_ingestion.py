import sqlite3
import unittest
from pathlib import Path
from scripts.ingest_dig_that_lick_100_years import (
    deduplicate_tracks, import_tracks, parse_segment_duration, parse_time_location,
)
ROOT=Path(__file__).resolve().parents[1]

class DigThatLick100YearsIngestionTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT/"data"/"schema.sql").read_text(encoding="utf-8"))
    def tearDown(self): self.db.close()

    def test_segment_duration_and_time_location(self):
        self.assertEqual(parse_segment_duration("audio_0.00.00.000000-0.07.29.373333"),(0,449373))
        self.assertEqual(parse_time_location('Live "University of Illinois", Champaign, IL, March 10, 1963'),
          ("1963-03-10","day",'Live "University of Illinois", Champaign, IL',"University of Illinois"))
        self.assertEqual(parse_time_location("Brooklyn, NY, 1999 & 2000"),
          (None,"unknown","Brooklyn, NY, 1999 & 2000",None))

    def test_duplicate_track_ids_keep_best_match_cost(self):
        rows=[{"track_id":1,"match_cost":2,"title":"Tune","release_id":"release-from-complementary-copy",
                "musician_instrument":[{"musician_id":2,"instrument_id":3,"musician_name":"A","instrument_name":"p"}],
                "_source_file":"late.json"},
              {"track_id":1,"match_cost":0,"title":"Tune",
                "musician_instrument":[{"musician_id":1,"instrument_id":2,"musician_name":"B","instrument_name":"ts"}],
                "_source_file":"early.json"},
              {"track_id":2,"match_cost":1,"title":"Other","_source_file":"late.json"}]
        unique,duplicates=deduplicate_tracks(rows)
        self.assertEqual((len(unique),duplicates),(2,1))
        merged=next(x for x in unique if x["track_id"]==1)
        self.assertEqual(merged["match_cost"],0)
        self.assertEqual(merged["release_id"],"release-from-complementary-copy")
        self.assertEqual(len(merged["musician_instrument"]),2)
        self.assertEqual(merged["_source_files"],["early.json","late.json"])

    def test_import_creates_candidate_recordings_works_people_and_credits(self):
        track={"track_id":56632,"title":"South Street Exit","trackname":"South Street Exit",
          "album":"The Illinois Concert","labelid":"Blue_Note_7243-4-99826-2-8","release_id":"40866",
          "session_full_id":"D4890","session_id":"6412","tune_id":"111329",
          "filename":"../album/4 South Street Exit.aiff","match_cost":0,
          "segmentid":"audio_0.00.00.000000-0.07.29.373333","audioid":"audio-id",
          "time_location":'Live "University of Illinois", Champaign, IL, March 10, 1963',
          "_source_file":"1960s.csv_110_musinstr.json",
          "musician_instrument":[
            {"musician_name":"Herbie Hancock","musician_id":2357,"instrument_name":"p","instrument_id":2},
            {"musician_name":"Eric Dolphy","musician_id":22982,"instrument_name":"as","instrument_id":10},
            {"musician_name":"Eric Dolphy","musician_id":22982,"instrument_name":"fl","instrument_id":32}]}
        result=import_tracks(self.db,[track]); self.db.commit()
        self.assertEqual(result["unique_tracks"],1)
        self.assertEqual(result["recordings"],1)
        self.assertEqual(result["sessions"],1)
        self.assertEqual(result["works"],1)
        self.assertEqual(result["people"],2)
        self.assertEqual(self.db.execute("SELECT recording_date FROM recording").fetchone()[0],"1963-03-10")
        self.assertEqual(self.db.execute("SELECT duration_ms FROM recording").fetchone()[0],449373)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_credit").fetchone()[0],2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_credit_instrument").fetchone()[0],3)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_work").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_track").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM recording_session_track WHERE match_status='candidate'").fetchone()[0],1)
