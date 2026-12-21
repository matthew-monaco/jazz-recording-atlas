"""Tests MusicBrainz release-history ingestion and precision-aware chronology handling."""

import sqlite3
import unittest
from unittest.mock import Mock

from scripts.ingest_musicbrainz import register_source
from scripts.ingest_release_history import (
    import_release_appearance, release_track_entries, browse_recording_releases,
)

class ReleaseHistoryTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(open("data/schema.sql",encoding="utf-8").read())
        register_source(self.db)
        self.db.execute("INSERT INTO recording(id,canonical_title) VALUES('recording-local','Blue Train')")
        self.db.execute("""INSERT INTO external_identifier
            (id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES('xid','recording','recording-local','musicbrainz-recording','recording-mbid',?)""",
            ("musicbrainz-core",))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def release(self):
        return {
            "id":"release-mbid","title":"Blue Train","date":"1957-09",
            "country":"US","label-info":[{"catalog-number":"CL 1093","label":{"name":"Columbia"}}],
            "media":[{"position":1,"format":"12\\\" Vinyl","tracks":[
                {"position":1,"title":"Blue Train","length":640000,
                 "recording":{"id":"recording-mbid","title":"Blue Train","length":639000}},
                {"position":2,"title":"Moment's Notice","recording":{"id":"unknown-mbid","title":"Moment's Notice"}},
            ]}],
        }

    def test_release_tracks_are_linked_to_known_recordings(self):
        releases, tracks=import_release_appearance(self.db,self.release())
        self.assertEqual((releases,tracks),(1,2))
        row=self.db.execute("""SELECT r.title,r.release_date,r.label,r.catalog_number,
            rt.recording_id,rt.track_number,rt.track_title
            FROM release_track rt JOIN release r ON r.id=rt.release_id
            WHERE rt.track_number=1""").fetchone()
        self.assertEqual(row,("Blue Train","1957-09","Columbia","CL 1093","recording-local",1,"Blue Train"))
        self.assertIsNone(self.db.execute("SELECT recording_id FROM release_track WHERE track_number=2").fetchone()[0])

    def test_release_artist_credit_is_imported_from_album_metadata(self):
        self.db.execute("INSERT INTO person(id,canonical_name) VALUES(?,?)", ("p-miles", "Miles Davis"))
        self.db.execute(
            """INSERT INTO external_identifier
               (id,entity_type,entity_id,namespace,external_id,source_id)
               VALUES(?,?,?,?,?,?)""",
            ("artist-xid", "person", "p-miles", "musicbrainz-artist", "artist-mbid", "musicbrainz-core"),
        )
        release = self.release()
        release["artist-credit"] = [{
            "name": "Miles Davis",
            "artist": {"id": "artist-mbid", "name": "Miles Davis", "type": "Person"},
        }]
        import_release_appearance(self.db, release)
        credit = self.db.execute(
            """SELECT credited_name,artist_type,person_id,source_status
               FROM release_artist_credit"""
        ).fetchone()
        self.assertEqual(credit, ("Miles Davis", "person", "p-miles", "verified"))

    def test_unmapped_release_artist_is_not_guessed_to_be_a_person_or_group(self):
        release = self.release()
        release["artist-credit"] = [{
            "name": "Unknown Ensemble",
            "artist": {"id": "unmapped-artist", "name": "Unknown Ensemble", "type": "Group"},
        }]
        import_release_appearance(self.db, release)
        credit = self.db.execute(
            "SELECT artist_type,person_id,group_id,source_status FROM release_artist_credit"
        ).fetchone()
        self.assertEqual(credit, ("unknown", None, None, "candidate"))

    def test_release_artist_import_is_idempotent(self):
        release = self.release()
        release["artist-credit"] = [{
            "name": "Unknown Artist",
            "artist": {"id": "unmapped-artist", "name": "Unknown Artist", "type": "Person"},
        }]
        import_release_appearance(self.db, release)
        import_release_appearance(self.db, release)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM release_artist_credit").fetchone()[0], 1)

    def test_earlier_release_updates_recording_but_later_does_not(self):
        self.db.execute("UPDATE recording SET earliest_release_date='1960' WHERE id='recording-local'")
        import_release_appearance(self.db,self.release())
        self.assertEqual(self.db.execute("SELECT earliest_release_date FROM recording").fetchone()[0],"1957-09")
        later=self.release(); later["id"]="later"; later["date"]="1962"
        import_release_appearance(self.db,later)
        self.assertEqual(self.db.execute("SELECT earliest_release_date FROM recording").fetchone()[0],"1957-09")

    def test_partial_date_does_not_overwrite_more_precise_date(self):
        self.db.execute("UPDATE recording SET earliest_release_date='1957-09' WHERE id='recording-local'")
        earlier_but_imprecise=self.release()
        earlier_but_imprecise["date"]="1957"
        import_release_appearance(self.db,earlier_but_imprecise)
        self.assertEqual(self.db.execute("SELECT earliest_release_date FROM recording").fetchone()[0],"1957-09")

    def test_earlier_month_in_same_year_updates_known_release_date(self):
        self.db.execute("UPDATE recording SET earliest_release_date='1957-09' WHERE id='recording-local'")
        earlier=self.release()
        earlier["date"]="1957-08"
        import_release_appearance(self.db,earlier)
        self.assertEqual(self.db.execute("SELECT earliest_release_date FROM recording").fetchone()[0],"1957-08")

    def test_release_track_parser_preserves_disc_and_track_positions(self):
        entries=release_track_entries(self.release())
        self.assertEqual((entries[0]["discNumber"],entries[0]["trackNumber"]),(1,1))
        self.assertEqual(entries[0]["durationMs"],640000)

    def test_browse_queries_releases_for_known_recording_identity(self):
        client=Mock()
        client.get.side_effect=[
            {"releases":[{"id":"release-1"}],"release-count":2},
            {"releases":[{"id":"release-2"}],"release-count":2},
        ]
        result=browse_recording_releases(client,"recording-mbid",1)
        self.assertEqual({item["id"] for item in result},{"release-1","release-2"})
        first_entity,first_params=client.get.call_args_list[0].args
        second_entity,second_params=client.get.call_args_list[1].args
        self.assertEqual(first_entity,"release")
        self.assertEqual(first_params["recording"],"recording-mbid")
        self.assertEqual(second_params["recording"],"recording-mbid")
        self.assertEqual(second_params["offset"],1)

if __name__=="__main__":
    unittest.main()
