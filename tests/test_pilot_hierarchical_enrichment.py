import json
import sqlite3
import unittest

from scripts.enrich_pilot_hierarchical import personnel_lines, parse_recorded_period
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
* Art Blakey – drums
* Bobby Timmons – piano
"""
        rows, _ = personnel_lines(text)
        self.assertEqual([row["name"] for row in rows], ["Art Blakey", "Bobby Timmons"])

    def test_multi_session_periods_are_reduced_to_year_precision(self):
        self.assertEqual(parse_recorded_period("March 2 and April 22, 1959"), ("1959", "year"))
        self.assertEqual(parse_recorded_period("June 25, July 1, and August 18, 1959"), ("1959", "year"))
        self.assertEqual(parse_recorded_period("May 4–5, 1959 December 2, 1959"), ("1959", "year"))
        self.assertEqual(parse_recorded_period("October 30, 1958"), ("1958-10-30", "day"))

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
