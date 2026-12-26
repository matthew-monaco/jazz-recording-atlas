import json
import tempfile
import unittest
from pathlib import Path

from scripts.compare_musicbrainz_shadow_candidates import compare_candidates


class ShadowCandidateComparisonTests(unittest.TestCase):
    def test_compares_release_groups_by_exact_id(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            live = root / "live.json"
            live.write_text(json.dumps({
                "fetched_at": "2026-12-26T00:00:00Z",
                "releases": [
                    {"release_group_mbid": "same"},
                    {"release_group_mbid": "live-only"},
                    {"release_group_mbid": "same"},
                ],
            }), encoding="utf-8")
            shadow = root / "shadow.jsonl"
            shadow.write_text("\n".join([
                json.dumps({"release_group_mbid": "same", "editions": [{}, {}]}),
                json.dumps({"release_group_mbid": "shadow-only", "editions": [{}]}),
            ]) + "\n", encoding="utf-8")

            result = compare_candidates(live, shadow)
            self.assertEqual(result["live_unique_release_groups"], 2)
            self.assertEqual(result["shadow_unique_release_groups"], 2)
            self.assertEqual(result["overlap_release_groups"], 1)
            self.assertEqual(result["shadow_only_release_groups"], 1)
            self.assertEqual(result["live_only_release_groups"], 1)
            self.assertEqual(result["shadow_release_editions"], 3)


if __name__ == "__main__":
    unittest.main()
