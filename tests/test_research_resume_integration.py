import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.rebuild_album import research_album
from scripts.research_checkpoint import ResearchCheckpoint


SPOTIFY_ID = "1234567890123456789012"


class FakeMusicBrainz:
    recording_calls = 0

    def __init__(self):
        pass

    def release(self, release_id):
        return {
            "id": release_id,
            "title": "Sample Album",
            "date": "1959-01-01",
            "artist-credit": [{"name": "Sample Artist", "artist": {"name": "Sample Artist"}}],
            "media": [{
                "tracks": [{
                    "title": "Sample Tune",
                    "length": 180000,
                    "recording": {
                        "id": "recording-1",
                        "title": "Sample Tune",
                        "length": 180000,
                        "artist-credit": [{"name": "Sample Artist", "artist": {"name": "Sample Artist"}}],
                    },
                }],
            }],
        }

    def recording(self, recording_id):
        type(self).recording_calls += 1
        return {"id": recording_id, "releases": [], "relations": []}


class ResearchResumeIntegrationTests(unittest.TestCase):
    def setUp(self):
        FakeMusicBrainz.recording_calls = 0
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.album = {
            "id": "sample-album",
            "title": "Sample Album",
            "artist": "Sample Artist",
            "musicbrainz_release_id": "release-1",
            "lyricist_status_overrides":{"Sample Tune":"instrumental"},
            "lyricist_status_source_url":"https://example.org/album",
        }
        self.people = [{
            "name": "Sample Performer", "mbid": "performer-1",
            "instruments": ["piano"], "source": "MusicBrainz",
        }]
        self.composers = [{
            "name": "Sample Composer", "mbid": "composer-1",
            "source": "MusicBrainz",
        }]

    def tearDown(self):
        self.temp.cleanup()

    def test_second_run_reuses_recording_and_completed_enrichment_stages(self):
        checkpoint = ResearchCheckpoint(self.album, self.root)
        patches = [
            patch("scripts.rebuild_album.MusicBrainz", FakeMusicBrainz),
            patch("scripts.rebuild_album.relation_people", return_value=(self.people, self.composers, [])),
            patch("scripts.rebuild_album.recording_date_from_relations", return_value="1959-01-01"),
            patch("scripts.rebuild_album.spotify_id_from_relations", return_value=SPOTIFY_ID),
            patch("scripts.rebuild_album.spotify_album_id", return_value=None),
            patch("scripts.rebuild_album.person_dates", return_value={
                "birth_year": "1900", "death_year": "1980", "wikidata_id": "Q1",
                "life_dates": "1900-1980", "life_dates_source_url": "https://www.wikidata.org/wiki/Q1",
            }),
            patch("scripts.rebuild_sources.enrich_missing", side_effect=lambda album, report: report),
        ]
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6] as enrich:
            first = research_album(self.album, {}, checkpoint=checkpoint)
            self.assertTrue(first["publication_ready"])
            self.assertEqual(FakeMusicBrainz.recording_calls, 1)
            self.assertEqual(enrich.call_count, 1)

            second = research_album(self.album, {}, checkpoint=checkpoint)
            self.assertTrue(second["publication_ready"])
            self.assertEqual(len(second["tracks"]), 1)
            self.assertEqual(FakeMusicBrainz.recording_calls, 1)
            self.assertEqual(enrich.call_count, 1)
            self.assertTrue(checkpoint.is_stage_complete("edition_history"))
            self.assertTrue(checkpoint.is_stage_complete("secondary_enrichment"))
            self.assertTrue(checkpoint.is_stage_complete("person_enrichment"))
            self.assertTrue(checkpoint.is_stage_complete("spotify_matching"))


if __name__ == "__main__":
    unittest.main()
