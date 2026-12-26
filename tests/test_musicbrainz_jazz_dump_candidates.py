import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.discover_musicbrainz_jazz_dump_candidates import select_families


class JazzDumpCandidateTests(unittest.TestCase):
    def test_selects_only_exact_jazz_tagged_album_release_groups(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            db_path = root / "entities.sqlite"
            con = sqlite3.connect(db_path)
            con.execute("CREATE TABLE mb_entity(entity_type TEXT, mbid TEXT, payload_json TEXT)")
            entities = [
                ("release-group", "jazz-album", {"id": "jazz-album", "primary-type": "Album", "tags": [{"name": "Jazz", "count": 12}]}),
                ("release-group", "rock-album", {"id": "rock-album", "primary-type": "Album", "tags": [{"name": "rock"}]}),
                ("release-group", "jazz-single", {"id": "jazz-single", "primary-type": "Single", "tags": [{"name": "jazz"}]}),
                ("artist", "jazz-artist", {"id": "jazz-artist", "tags": [{"name": "jazz"}]}),
            ]
            con.executemany(
                "INSERT INTO mb_entity VALUES(?,?,?)",
                [("release-group" if kind == "release-group" else kind, mbid, json.dumps(payload)) for kind, mbid, payload in entities],
            )
            con.commit()
            con.close()

            families = root / "families.jsonl"
            families.write_text(
                "\n".join([
                    json.dumps({"album_family_key": "rg:jazz-album", "release_group_mbid": "jazz-album", "editions": [{"media": [{"tracks": [{"title": "A"}]}]}]}),
                    json.dumps({"album_family_key": "rg:rock-album", "release_group_mbid": "rock-album", "editions": []}),
                ]) + "\n",
                encoding="utf-8",
            )
            output = root / "jazz-families.jsonl"
            summary = select_families(db_path, families, output)
            rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]

            self.assertEqual(summary["candidate_families_written"], 1)
            self.assertEqual(summary["candidate_editions_written"], 1)
            self.assertEqual(summary["candidate_tracks_written"], 1)
            self.assertEqual(rows[0]["release_group_mbid"], "jazz-album")
            self.assertEqual(rows[0]["shadow_discovery"]["method"], "exact_release_group_jazz_tag")
            self.assertEqual(summary["publication"], "disabled_human_verification_required")


if __name__ == "__main__":
    unittest.main()
