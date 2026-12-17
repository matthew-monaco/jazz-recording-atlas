import sqlite3
import unittest
from pathlib import Path
from scripts.export_site import export_catalog

ROOT = Path(__file__).resolve().parents[1]


class ExportSearchMetadataTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
        self.db.execute(
            "INSERT INTO person(id,canonical_name,birth_date,death_date) VALUES(?,?,?,?)",
            ("p-performer", "Miles Davis", "1926-05-26", "1991-09-28"),
        )
        self.db.execute(
            "INSERT INTO person_alias(person_id,alias) VALUES(?,?)",
            ("p-performer", "Miles Dewey Davis"),
        )
        self.db.execute(
            "INSERT INTO person(id,canonical_name,birth_date) VALUES(?,?,?)",
            ("p-composer", "Thelonious Monk", "1917-10-10"),
        )
        self.db.execute(
            "INSERT INTO person(id,canonical_name) VALUES(?,?)",
            ("p-lyricist", "Bernie Hanighen"),
        )
        self.db.execute(
            "INSERT INTO recording(id,canonical_title,duration_ms,review_status) VALUES(?,?,?,?)",
            ("r-1", "'Round Midnight", 340000, "verified"),
        )
        self.db.execute(
            """INSERT INTO recording_credit(id,recording_id,person_id,credit_type,source_status)
               VALUES(?,?,?,?,?)""",
            ("rc-1", "r-1", "p-performer", "performer", "verified"),
        )
        self.db.execute(
            "INSERT INTO musical_work(id,canonical_title) VALUES(?,?)",
            ("w-1", "'Round Midnight"),
        )
        self.db.execute(
            "INSERT INTO recording_work(recording_id,work_id) VALUES(?,?)",
            ("r-1", "w-1"),
        )
        self.db.executemany(
            """INSERT INTO work_credit(id,work_id,person_id,role,source_status)
               VALUES(?,?,?,?,?)""",
            [
                ("wc-1", "w-1", "p-composer", "composer", "verified"),
                ("wc-2", "w-1", "p-lyricist", "lyricist", "candidate"),
            ],
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()


    def test_group_artist_credit_exports_as_group_not_personnel(self):
        self.db.execute(
            "INSERT INTO musical_group(id,name) VALUES(?,?)",
            ("g-bill-evans-trio", "Bill Evans Trio"),
        )
        self.db.execute(
            """INSERT INTO recording_artist_credit
               (id,recording_id,artist_mbid,credited_name,artist_type,group_id,source_status,display_order)
               VALUES(?,?,?,?,?,?,?,?)""",
            ("rac-1", "r-1", "mbid-trio", "Bill Evans Trio", "group",
             "g-bill-evans-trio", "candidate", 1),
        )
        recording = export_catalog(self.db)[0]
        self.assertEqual(recording["groupName"], "Bill Evans Trio")
        self.assertEqual(recording["artistCredits"][0]["entityType"], "group")
        self.assertEqual(recording["artistCredits"][0]["name"], "Bill Evans Trio")
        self.assertEqual([credit["name"] for credit in recording["credits"]], ["Miles Davis"])

    def test_export_keeps_performance_and_work_credits_separate(self):
        recording = export_catalog(self.db)[0]
        self.assertEqual([credit["name"] for credit in recording["credits"]], ["Miles Davis"])
        self.assertEqual(recording["credits"][0]["aliases"], ["Miles Dewey Davis"])
        self.assertEqual(recording["works"][0]["title"], "'Round Midnight")
        self.assertEqual(
            [(credit["name"], credit["role"]) for credit in recording["works"][0]["credits"]],
            [("Thelonious Monk", "composer"), ("Bernie Hanighen", "lyricist")],
        )


if __name__ == "__main__":
    unittest.main()
