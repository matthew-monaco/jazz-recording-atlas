"""Tests explicit, corroborated duplicate merges and preservation of linked release-history data."""

import sqlite3
import unittest
from scripts.merge_confirmed_duplicates import merge_recording, choose_survivor


class ConfirmedMergeTests(unittest.TestCase):
    def record(self, rid, date):
        return {"id":rid,"title":"Blue Bossa","durationSeconds":300,
                "earliestReleaseDate":{"value":date} if date else {},
                "artistCredits":[{"name":"Kenny Dorham"}],
                "externalIdentifiers":[{"namespace":"isrc","value":"USAAA1234567"}]}

    def test_earliest_release_is_canonical(self):
        self.assertEqual(choose_survivor([self.record("later","1964-01-01"),self.record("early","1963")]),"early")

    def test_incomparable_partial_dates_do_not_merge(self):
        self.assertIsNone(choose_survivor([self.record("year","1963"),self.record("day","1963-02-01")]))

    def test_no_release_dates_do_not_merge(self):
        self.assertIsNone(choose_survivor([self.record("a",None),self.record("b",None)]))

    def test_merge_preserves_release_history_and_credits(self):
        db=sqlite3.connect(":memory:")
        db.executescript(open("data/schema.sql",encoding="utf-8").read())
        db.execute("INSERT INTO source(id,name,source_type) VALUES('src','Test','other')")
        db.execute("INSERT INTO person(id,canonical_name) VALUES('p','Player')")
        db.execute("INSERT INTO instrument(id,name) VALUES('i','trumpet')")
        db.execute("INSERT INTO musical_work(id,canonical_title) VALUES('w','Blue Bossa')")
        db.execute("INSERT INTO recording(id,canonical_title,earliest_release_date) VALUES('keep','Blue Bossa','1963')")
        db.execute("INSERT INTO recording(id,canonical_title,earliest_release_date) VALUES('drop','Blue Bossa','1964')")
        db.execute("INSERT INTO release(id,title,release_date) VALUES('rel','Album','1970')")
        db.execute("INSERT INTO recording_session(id,source_id,source_url,source_locator,confidence,review_status) VALUES('sess','src','https://example.org','session-1','medium','candidate')")
        db.execute("INSERT INTO recording_session_track(id,session_id,recording_id,source_track_title,track_position,match_status) VALUES('st','sess','drop','Blue Bossa','1','candidate')")
        db.execute("INSERT INTO release_track(id,release_id,recording_id,track_number,track_title) VALUES('rt','rel','drop',1,'Blue Bossa')")
        db.execute("INSERT INTO recording_credit(id,recording_id,person_id,credit_type) VALUES('rc','drop','p','performer')")
        db.execute("INSERT INTO recording_credit_instrument(credit_id,instrument_id) VALUES('rc','i')")
        db.execute("INSERT INTO recording_work(recording_id,work_id) VALUES('drop','w')")
        db.execute("INSERT INTO recording_identifier_observation(id,recording_id,namespace,external_id,source_id) VALUES('obs','drop','isrc','USAAA1234567','src')")
        db.execute("INSERT INTO source_assertion(id,entity_type,entity_id,field_name,asserted_value,source_id) VALUES('sa','recording','drop','title','Blue Bossa','src')")
        merge_recording(db,"keep","drop")
        self.assertIsNone(db.execute("SELECT id FROM recording WHERE id='drop'").fetchone())
        self.assertEqual(db.execute("SELECT recording_id FROM release_track WHERE id='rt'").fetchone()[0],"keep")
        self.assertEqual(db.execute("SELECT recording_id FROM recording_session_track WHERE id='st'").fetchone()[0],"keep")
        self.assertEqual(db.execute("SELECT recording_id FROM recording_credit WHERE recording_id='keep' AND person_id='p'").fetchone()[0],"keep")
        self.assertEqual(db.execute("SELECT rci.instrument_id FROM recording_credit_instrument rci JOIN recording_credit rc ON rc.id=rci.credit_id WHERE rc.recording_id='keep'").fetchone()[0],"i")
        self.assertEqual(db.execute("SELECT recording_id FROM recording_work").fetchone()[0],"keep")
        self.assertEqual(db.execute("SELECT recording_id FROM recording_identifier_observation").fetchone()[0],"keep")
        self.assertEqual(db.execute("SELECT entity_id FROM source_assertion WHERE id='sa'").fetchone()[0],"keep")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM merge_decision WHERE decision='merged'").fetchone()[0],1)
        db.close()


if __name__=="__main__": unittest.main()
