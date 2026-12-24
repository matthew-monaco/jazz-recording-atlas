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
                                "type": "performer",
                                "attributes": ["Piano"],
                                "target-type": "artist",
                                "direction": "forward",
                                "artist": {"id": "performer-1", "name": "Performer"},
                            },
                        ],
                    }],
                }],
            }) + "\n", encoding="utf-8")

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
            }) + "\n", encoding="utf-8")

            artist_file = root / "artist.jsonl"
            artist_file.write_text(json.dumps({
                "id": composer_id,
                "name": "Composer",
                "life-span": {"begin": "1900", "end": "1980", "ended": True},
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
            }) + "\n", encoding="utf-8")

            with artist_file.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({
                    "id": "performer-1",
                    "name": "Performer",
                    "life-span": {"begin": "1920", "end": "1990", "ended": True},
                }) + "\n")

            instrument_file = root / "instrument.jsonl"
            instrument_file.write_text(json.dumps({"id": "instrument-piano", "name": "Piano"}) + "\n", encoding="utf-8")
            recording_file = root / "recording.jsonl"
            recording_file.write_text(json.dumps({
                "id": recording_id,
                "title": "Tune",
                "length": 210000,
                "relations": [{
                    "type": "performance",
                    "target-type": "work",
                    "direction": "forward",
                    "work": {"id": work_id, "title": "Tune"},
                }],
            }) + "\n", encoding="utf-8")

            database = root / "entities.sqlite"
            ingest([("work", work_file), ("artist", artist_file), ("recording", recording_file), ("instrument", instrument_file)], database)
            output = root / "enriched.jsonl"
            stats = run(release, database, output)

            album = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
            track = album["media"][0]["tracks"][0]
            self.assertEqual(stats["albums_enriched"], 1)
            self.assertEqual(len(track["work_candidates"]), 1)
            self.assertEqual(track["work_candidates"][0]["work_mbid"], work_id)
            work_claims = track["work_candidates"][0]["recording_work_relationship_claims"]
            self.assertEqual(len(work_claims), 1)
            self.assertEqual(work_claims[0]["source"], "recording_entity_relationship")
            self.assertEqual(len(work_claims[0]["corroborating_sources"]), 2)
            self.assertEqual(
                {source["source"] for source in work_claims[0]["corroborating_sources"]},
                {"recording_entity_relationship", "work_entity_reverse_relationship"},
            )
            self.assertEqual(track["recording_length_ms"], 210000)
            composer_claim = track["work_candidates"][0]["artist_relationship_claims"][0]
            self.assertEqual(composer_claim["artist_entity"]["life_span"]["begin"], "1900")
            self.assertEqual(track["work_candidates"][0]["lyricist_credit_status"], "no_lyricist_relationship_found_in_staged_entities")
            self.assertEqual(len(track["recording_personnel_relationship_claims"]), 1)
            self.assertEqual(track["recording_personnel_relationship_claims"][0]["target_mbid"], "performer-1")
            self.assertEqual(track["recording_personnel_relationship_claims"][0]["source"], "embedded_release_dump_recording")
            self.assertEqual(track["recording_personnel_relationship_claims"][0]["artist_entity"]["life_span"]["end"], "1990")
            self.assertEqual(track["recording_personnel_relationship_claims"][0]["instrument_attribute_matches"][0]["instrument_mbid"], "instrument-piano")
            self.assertEqual(track["personnel_relationship_status"], "direct_recording_relationships_found")


if __name__ == "__main__":
    unittest.main()
