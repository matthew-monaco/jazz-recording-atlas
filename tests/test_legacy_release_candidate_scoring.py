import json
import tempfile
import unittest
from pathlib import Path

from scripts.build_legacy_release_candidates import build


class LegacyReleaseCandidateScoringTests(unittest.TestCase):
    def test_counts_each_required_slot_and_does_not_treat_edition_year_as_verified(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            records = []
            for index in range(3):
                records.append({
                    "externalIdentifiers": [{
                        "namespace": "musicbrainz-recording",
                        "value": f"00000000-0000-4000-8000-{index:012d}",
                    }],
                    "title": f"Track {index + 1}",
                    "durationSeconds": 180,
                    "releaseAppearances": [{
                        "releaseId": "11111111-1111-4111-8111-111111111111",
                        "title": "Example Album",
                        "artistCredits": [{"name": "Example Artist"}],
                        "date": "1960",
                        "trackNumber": index + 1,
                        "discNumber": 1,
                        "trackTitle": f"Track {index + 1}",
                    }],
                    "works": [],
                    "credits": [],
                })
            shard = root / "recordings-1.json"
            shard.write_text(json.dumps(records), encoding="utf-8")
            result = build([shard])
            self.assertEqual(result["candidate_count"], 1)
            album = result["candidates"][0]
            # 3 album slots + 5 per track. Present: album title/artist,
            # each track title and duration. Missing: original year plus
            # composer, lyricist status and personnel for each track.
            self.assertEqual(album["required_slot_count"], 18)
            self.assertEqual(album["missing_requirement_count"], 10)
            self.assertEqual(album["completion_percent"], 44.44)
            self.assertEqual(album["candidate_release_year"], "1960")
            self.assertEqual(album["original_release_year_status"], "unverified_candidate_dates_only")
            self.assertFalse(album["required_original_release_year_verified"])
            self.assertEqual(album["missing_field_counts"]["verified_original_release_year"], 1)


if __name__ == "__main__":
    unittest.main()
