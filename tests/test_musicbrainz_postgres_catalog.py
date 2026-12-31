import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.ingest_musicbrainz_postgres_catalog import import_catalog


class MusicBrainzPostgresCatalogTests(unittest.TestCase):
    def write_csv(self, path, fields, rows):
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def test_imports_release_families_recordings_works_and_track_personnel(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            release_csv = tmp / "releases.csv"
            track_csv = tmp / "tracks.csv"
            recording_csv = tmp / "recordings.csv"
            release = {
                "release_mbid":"release-mbid", "title":"Kind of Blue",
                "release_group_mbid":"release-group-mbid", "release_group_title":"Kind of Blue",
                "date":"1959-08-17", "country":"US", "release_artist_credit":"Miles Davis",
                "release_artist_credit_id":"1",
                "release_artist_credits_json":json.dumps([
                    {"id":"miles-mbid","name":"Miles Davis","type":"Person","begin_date":"1926","end_date":"1991"}
                ]),
                "labels_json":json.dumps([{"name":"Columbia","label_mbid":"label-mbid","catalog_number":"CL 1355"}]),
            }
            work_relations = [{
                "target-type":"work", "type":"performance",
                "work":{"id":"work-mbid","title":"So What","relations":[
                    {"target-type":"artist","type":"composer","artist":{"id":"composer-mbid","name":"Miles Davis"}}
                ]}
            }]
            personnel_relations = [{
                "target-type":"artist","type":"piano",
                "artist":{"id":"pianist-mbid","name":"Wynton Kelly","type":"Person"},
                "attributes":["piano"],
            }]
            session_relations = [{"target-type":"place","type":"recorded at","begin":"1959-03-02","place":{"id":"studio-mbid","name":"Columbia 30th Street Studio","area":{"name":"New York"}}}]
            recording = {
                "recording_mbid":"recording-mbid", "recording_title":"So What",
                "recording_length_ms":"562000",
                "recording_artist_credits_json":json.dumps([
                    {"id":"miles-mbid","name":"Miles Davis","type":"Person","begin_date":"1926","end_date":"1991"}
                ]),
                "recording_artist_relations_json":json.dumps(personnel_relations),
                "recording_work_relations_json":json.dumps(work_relations),
                "recording_session_relations_json":json.dumps(session_relations),
            }
            track = {
                "release_mbid":"release-mbid", "medium_position":"1", "track_position":"1",
                "printed_track_number":"A1", "track_title":"So What", "track_mbid":"track-mbid",
                "recording_mbid":"recording-mbid", "recording_length_ms":"562000",
                "track_artist_credit":"Miles Davis",
            }
            self.write_csv(release_csv, list(release), [release])
            self.write_csv(track_csv, list(track), [track])
            self.write_csv(recording_csv, list(recording), [recording])
            db = sqlite3.connect(":memory:")
            db.executescript((root / "data" / "schema.sql").read_text(encoding="utf-8"))
            summary = import_catalog(db, release_csv, track_csv, recording_csv)

            self.assertEqual(summary["releases_imported"], 1)
            self.assertEqual(summary["release_tracks_imported"], 1)
            self.assertEqual(summary["recordings_imported"], 1)
            self.assertEqual(summary["release_group_families_imported"], 1)
            self.assertEqual(db.execute("SELECT canonical_title,duration_ms,recording_date,earliest_release_date FROM recording").fetchone(),
                             ("So What",562000,"1959-03-02","1959-08-17"))
            self.assertEqual(db.execute("SELECT credited_name FROM recording_artist_credit").fetchone()[0],"Miles Davis")
            self.assertEqual(db.execute("SELECT canonical_title FROM musical_work").fetchone()[0],"So What")
            self.assertEqual(db.execute("SELECT role FROM work_credit").fetchone()[0],"composer")
            self.assertEqual(db.execute("SELECT canonical_name FROM person WHERE musicbrainz_id='pianist-mbid'").fetchone()[0],"Wynton Kelly")
            self.assertEqual(db.execute("SELECT name FROM instrument").fetchone()[0],"piano")
            self.assertEqual(db.execute("SELECT name,catalog_number FROM release_label").fetchone(),("Columbia","CL 1355"))
            self.assertEqual(db.execute("SELECT label,catalog_number FROM release").fetchone(),("Columbia","CL 1355"))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM release_family_member").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT credited_name FROM release_track_artist_credit").fetchone()[0],"Miles Davis")
            db.close()


    def test_recording_session_export_uses_musicbrainz_link_date_components(self):
        sql = (Path(__file__).resolve().parents[1] / "scripts" / "musicbrainz_postgres_exports.sql").read_text(encoding="utf-8")
        self.assertIn("l.begin_date_year", sql)
        self.assertIn("l.end_date_year", sql)
        self.assertNotIn("NULLIF(l.begin_date,", sql)
        self.assertNotIn("NULLIF(l.end_date,", sql)


if __name__ == "__main__":
    unittest.main()
