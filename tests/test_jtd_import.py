"""Tests import of MIT-licensed Jazz Trio Database metadata by MusicBrainz recording identifier."""

import io
import json
import sqlite3
import unittest
import zipfile
from pathlib import Path

from scripts.ingest_jtd import import_records, iter_jtd_records, normalize_name


class JazzTrioDatabaseTests(unittest.TestCase):
    def test_normalizes_accents_and_names(self):
        self.assertEqual(normalize_name("Naná Vasconcelos"), "nana vasconcelos")

    def test_reads_metadata_json_from_annotation_archive(self):
        buffer = io.BytesIO()
        metadata = {
            "mbz_id": "00000000-0000-4000-8000-000000000001",
            "track_name": "Waltz for Debby",
            "recording_year": 1961,
            "bandleader": "Bill Evans",
            "musicians": {"pianist": "Bill Evans", "bassist": "Scott LaFaro", "drummer": "Paul Motian"},
        }
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("jtd/corpus_bill_evans/example/metadata.json", json.dumps(metadata))
        with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as archive:
            records = list(iter_jtd_records(archive))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0][0], "example")
        self.assertEqual(records[0][1]["musicians"]["bassist"], "Scott LaFaro")

    def test_imports_recording_date_and_trio_personnel_by_musicbrainz_id(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        db.execute(
            "INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('p1','Bill Evans','mb-person-1')"
        )
        metadata = {
            "mbz_id": "00000000-0000-4000-8000-000000000001",
            "track_name": "Waltz for Debby",
            "recording_year": 1961,
            "bandleader": "Bill Evans",
            "musicians": {"pianist": "Bill Evans", "bassist": "Scott LaFaro", "drummer": "Paul Motian"},
        }
        result = import_records(db, iter([("jtd-recording-1", metadata)]))
        self.assertEqual(result, (1, 1, 3, 1))
        recording_id = db.execute(
            """SELECT entity_id FROM external_identifier
            WHERE namespace='musicbrainz-recording' AND external_id=?""",
            (metadata["mbz_id"],),
        ).fetchone()[0]
        recording = db.execute(
            "SELECT canonical_title,recording_date,recording_date_precision FROM recording WHERE id=?",
            (recording_id,),
        ).fetchone()
        self.assertEqual(recording, ("Waltz for Debby", "1961", "year"))
        credits = db.execute(
            """SELECT p.canonical_name,rc.credit_type,i.name
            FROM recording_credit rc JOIN person p ON p.id=rc.person_id
            LEFT JOIN recording_credit_instrument rci ON rci.credit_id=rc.id
            LEFT JOIN instrument i ON i.id=rci.instrument_id
            WHERE rc.recording_id=? ORDER BY rc.credit_type,p.canonical_name""",
            (recording_id,),
        ).fetchall()
        self.assertIn(("Scott LaFaro", "performer", "Double Bass"), credits)
        self.assertIn(("Paul Motian", "performer", "Drums"), credits)
        self.assertIn(("Bill Evans", "leader", None), credits)
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM source_assertion WHERE entity_id=?", (recording_id,)).fetchone()[0],
            5,
        )

    def test_existing_recording_date_is_not_overwritten(self):
        db = sqlite3.connect(":memory:")
        schema = Path(__file__).resolve().parents[1] / "data" / "schema.sql"
        db.executescript(schema.read_text(encoding="utf-8"))
        from scripts.ingest_musicbrainz import stable_id
        mbid = "00000000-0000-4000-8000-000000000002"
        rid = stable_id("recording", mbid)
        db.execute(
            "INSERT INTO recording(id,canonical_title,recording_date,recording_date_precision) VALUES(?,?,?,?)",
            (rid, "Blue in Green", "1959-03-02", "day"),
        )
        db.execute(
            """INSERT INTO external_identifier(id,entity_type,entity_id,namespace,external_id,source_id)
            VALUES(?,?,?,?,?,?)""",
            (stable_id("recording-xid", mbid), "recording", rid, "musicbrainz-recording", mbid, None),
        )
        metadata = {
            "mbz_id": mbid, "track_name": "Blue in Green", "recording_year": 1960,
            "bandleader": "Miles Davis",
            "musicians": {"pianist": "Bill Evans", "bassist": "Paul Chambers", "drummer": "Jimmy Cobb"},
        }
        import_records(db, iter([("jtd-recording-2", metadata)]))
        current = db.execute("SELECT recording_date FROM recording WHERE id=?", (rid,)).fetchone()[0]
        self.assertEqual(current, "1959-03-02")


if __name__ == "__main__":
    unittest.main()
