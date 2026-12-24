import json
import tempfile
import unittest
from pathlib import Path

from scripts.enrich_musicbrainz_album_bundles import run
from scripts.ingest_musicbrainz_entity_dumps import ingest


class AlbumEnrichmentTests(unittest.TestCase):
    def test_work_and_personnel_links_attach_to_album_tracks_not_global_roster(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            recording_id = "rec-1"
            work_id = "work-1"
            composer_id = "artist-1"
            release = root / "release.jsonl"
            release.write_text(json.dumps({
                "review_unit": "album",
                "release_mbid": "rel-1",
                "release_group_mbid": "rg-1",
                "media": [{
                    "position": 1,
                    "tracks": [{
                        "recording_mbid": recording_id,
                        "title": "Tune",
                        "recording_relationships": [
                            {
                                "type": "performance",
                                "target-type": "work",
                                "direction": "forward",
                                "work": {"id": work_id, "title": "Tune"},
                            },
                            {
                                "type": "performer",
                                "target-type": "artist",
                                "direction": "forward",
                                "artist": {"id": "performer-1", "name": "Performer"},
                            },
                        ],
                    }],
                }],
            }) + "\\n", encoding="utf-8")

            work_file = root / "work.jsonl"
            work_file.write_text(json.dumps({
                "id": work_id,
                "title": "Tune",
                "relations": [
                    {
                        "type": "composer",
                        "target-type": "artist",
                        "direction": "backward",
                        "artist": {"id": composer_id, "name": "Composer"},
                    },
                    {
                        "type": "performance",
                        "target-type": "recording",
                        "direction": "forward",
                        "recording": {"id": recording_id, "title": "Tune"},
                    },
                ],
            }) + "\\n", encoding="utf-8")

            artist_file = root / "artist.jsonl"
            artist_file.write_text(json.dumps({
                "id": composer_id,
                "name": "Composer",
                "relations": [
                    {
                        "type": "composer",
                        "target-type": "work",
                        "direction": "forward",
                        "work": {"id": work_id, "title": "Tune"},
                    },
                    {
                        "type": "instrument",
                        "target-type": "instrument",
                        "direction": "forward",
                        "instrument": {"id": "piano", "name": "Piano"},
                    },
                ],
            }) + "\\n", encoding="utf-8")

            database = root / "entities.sqlite"
            ingest([("work", work_file), ("artist", artist_file)], database)
            output = root / "enriched.jsonl"
            stats = run(release, database, output)

            album = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
            track = album["media"][0]["tracks"][0]
            self.assertEqual(stats["albums_enriched"], 1)
            self.assertEqual(len(track["work_candidates"]), 1)
            self.assertEqual(track["work_candidates"][0]["work_mbid"], work_id)
            self.assertEqual(len(track["recording_personnel_relationship_claims"]), 1)
            self.assertEqual(track["recording_personnel_relationship_claims"][0]["target_mbid"], "performer-1")
            self.assertEqual(track["recording_personnel_relationship_claims"][0]["source"], "embedded_release_dump_recording")
            self.assertEqual(track["personnel_relationship_status"], "direct_recording_relationships_found")


if __name__ == "__main__":
    unittest.main()
