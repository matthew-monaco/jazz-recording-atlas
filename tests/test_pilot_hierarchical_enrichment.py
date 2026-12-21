import json
import sqlite3
import unittest

from scripts.enrich_pilot_hierarchical import personnel_lines, parse_recorded_period, fetch_rvg_session, mb_person, insert_track_credit, stable_id
from scripts.build_pilot_catalog import ensure_provisional_recording


class HierarchicalPilotEnrichmentTests(unittest.TestCase):
    def test_extracts_personnel_section_and_ignores_technical_credits(self):
        text = """== Personnel ==
* Lee Morgan – trumpet
* Benny Golson – tenor saxophone
=== Technical personnel ===
* Alfred Lion – producer
"""
        rows, locators = personnel_lines(text)
        self.assertEqual(
            [(row["name"], row["instrument"]) for row in rows],
            [("Lee Morgan", "trumpet"), ("Benny Golson", "tenor saxophone")],
        )
        self.assertIn("Personnel", locators)

    def test_extracts_ensemble_subsection_personnel(self):
        text = """== Art Blakey and the Jazz Messengers ==
* Art Blakey—drums
* Bobby Timmons—piano
* S. Neil Fujita—cover artwork
"""
        rows, _ = personnel_lines(text)
        self.assertEqual([row["name"] for row in rows], ["Art Blakey", "Bobby Timmons"])

    def test_multi_session_periods_are_reduced_to_year_precision(self):
        self.assertEqual(parse_recorded_period("March 2 and April 22, 1959"), ("1959", "year"))
        self.assertEqual(parse_recorded_period("June 25, July 1, and August 18, 1959"), ("1959", "year"))
        self.assertEqual(parse_recorded_period("May 4–5, 1959 December 2, 1959"), ("1959", "year"))
        self.assertEqual(parse_recorded_period("October 30, 1958"), ("1958-10-30", "day"))

    def test_rudy_van_gelder_session_parser_extracts_date_personnel_and_original_tracks(self):
        class Response:
            text = """<table>
            <tr><td>Date:</td><td>Thursday, October 30, 1958</td></tr>
            <tr><td>Label/Number:</td><td>Blue Note 4003</td></tr>
            <tr><td>Personnel:</td><td>Art Blakey (d) Lee Morgan (tp) Benny Golson (ts) Bobby Timmons (p) Jymie Merritt (b)</td></tr>
            <tr><td>Tracks:</td><td>Are You Real / Moanin' / The Drum Miniature Suite: (Drum Thunder / Cry A Blue Tear / Harlem's Disciples) / Along Came Betty / Blues March / Come Rain Or Come Shine</td></tr>
            <tr><td>Location:</td><td>Hackensack</td></tr>
            <tr><td>Producer:</td><td>Alfred Lion</td></tr>
            <tr><td>Liner Notes:</td><td>Original session details.</td></tr>
            </table>"""
            def raise_for_status(self): pass
        class Session:
            def get(self, url, timeout=45): return Response()
        album = {
            "tracks": ["Moanin'", "Are You Real", "Along Came Betty", "The Drum Thunder Suite",
                       "Blues March", "Come Rain or Come Shine"],
            "track_title_aliases": {"The Drum Thunder Suite": ["The Drum Miniature Suite"]}
        }
        result = fetch_rvg_session(Session(), "https://example.test/rvg0541", album)
        self.assertEqual(result["date"], "1958-10-30")
        self.assertEqual(len(result["personnel"]), 5)
        self.assertEqual(len(result["track_titles"]), 6)
        self.assertEqual(result["match_status"], "verified")

    def test_musicbrainz_person_alias_reuses_existing_person_id(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        from pathlib import Path
        db.executescript((Path(__file__).resolve().parents[1] / "data" / "schema.sql").read_text())
        db.execute("INSERT INTO source(id,name,source_type) VALUES('musicbrainz-core','MusicBrainz','database')")
        db.execute(
            "INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('person-existing','Cannonball Adderley','artist-1')"
        )
        class Response:
            def raise_for_status(self): pass
            def json(self):
                return {"artists":[{"id":"artist-1","name":'Julian "Cannonball" Adderley'}]}
        class Session:
            def get(self, *args, **kwargs): return Response()
        pid, mbid = mb_person(db, Session(), 'Julian "Cannonball" Adderley', 0)
        self.assertEqual(pid, "person-existing")
        self.assertEqual(mbid, "artist-1")
        self.assertEqual(
            db.execute("SELECT person_id FROM person_alias WHERE alias=?", ('Julian "Cannonball" Adderley',)).fetchone()[0],
            "person-existing",
        )
        self.assertEqual(db.execute("SELECT COUNT(*) FROM person").fetchone()[0], 1)
        db.close()

    def test_session_personnel_reuses_musicbrainz_credit_identity(self):
        from pathlib import Path
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.executescript((Path(__file__).resolve().parents[1] / "data" / "schema.sql").read_text())
        db.execute("INSERT INTO source(id,name,source_type,url) VALUES('wikipedia','Wikipedia','publication','https://en.wikipedia.org/')")
        db.execute("INSERT INTO recording(id,canonical_title) VALUES('rec','Kind of Blue')")
        db.execute("INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES('person-1','Bill Evans','artist-1')")
        mb_credit_id = stable_id("recording-credit", "rec:artist-1:performer")
        db.execute("""INSERT INTO recording_credit
            (id,recording_id,person_id,credit_type,credited_as,role_note,source_status,display_order)
            VALUES(?,?,?,'performer','Bill Evans','MusicBrainz recording-level relationship: piano','candidate',1)""",
            (mb_credit_id, "rec", "person-1"))
        self.assertTrue(insert_track_credit(
            db, "rec", "person-1", "Bill Evans", "piano", "https://en.wikipedia.org/wiki/Kind_of_Blue",
            "Personnel section", "session-1", "wikipedia", "verified", "high", "accepted"
        ))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_credit").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT source_status FROM recording_credit").fetchone()[0], "verified")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM recording_credit_instrument").fetchone()[0], 1)
        db.close()

    def test_provisional_performance_has_no_fabricated_musicbrainz_id(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        from pathlib import Path
        db.executescript((Path(__file__).resolve().parents[1] / "data" / "schema.sql").read_text())
        db.execute(
            "INSERT INTO source(id,name,source_type) VALUES('wikipedia','Wikipedia','publication')"
        )
        album = {
            "album": "Moanin'",
            "artist": "Art Blakey and the Jazz Messengers",
            "source_page": "https://en.wikipedia.org/wiki/Moanin%27",
        }
        release = {"id": "11247c89-dbee-43c8-b1ad-a76d984eb599"}
        rid = ensure_provisional_recording(db, album, release, "Are You Real", 2)
        row = db.execute("SELECT canonical_title,review_status FROM recording WHERE id=?", (rid,)).fetchone()
        self.assertEqual(tuple(row), ("Are You Real", "needs_review"))
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM external_identifier WHERE entity_id=?", (rid,)).fetchone()[0],
            0,
        )
        assertion = db.execute(
            "SELECT asserted_value FROM source_assertion WHERE entity_id=? AND field_name='identity_basis'",
            (rid,),
        ).fetchone()
        self.assertEqual(json.loads(assertion[0])["trackNumber"], 2)
        db.close()


if __name__ == "__main__":
    unittest.main()
