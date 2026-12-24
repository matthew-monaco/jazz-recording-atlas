import json
import tempfile
import unittest
from pathlib import Path

from scripts.run_musicbrainz_snapshot_pipeline import pipeline_arguments


class MusicBrainzSnapshotPipelineTests(unittest.TestCase):
    def test_builds_preflight_and_ingestion_arguments_from_download_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            inputs.mkdir()
            names = {
                "canonical_metadata": "canonical.csv",
                "canonical_release_map": "release-map.csv",
                "canonical_recording_map": "recording-map.csv",
                "release_jsonl": "release.jsonl",
            }
            paths = {}
            for key, name in names.items():
                path = inputs / name
                path.write_text("fixture\n", encoding="utf-8")
                paths[key] = str(path)
            entity_inputs = {}
            for kind in ("release-group", "artist", "recording", "work", "instrument"):
                path = inputs / f"{kind}.jsonl"
                path.write_text('{"id":"fixture"}\n', encoding="utf-8")
                entity_inputs[kind] = str(path)
            (root / "download-manifest.json").write_text(json.dumps({
                "json_snapshot": "20261223-001001",
                "canonical_snapshot": "20261217-080003",
                "pipeline_inputs": {**paths, "entity_inputs": entity_inputs},
            }), encoding="utf-8")

            preflight, ingestion, label = pipeline_arguments(root)

            self.assertEqual(label, "json-20261223-001001+canonical-20261217-080003")
            self.assertIn("--report", preflight)
            self.assertIn("--preflight-report", ingestion)
            self.assertIn("--work-dir", ingestion)
            for kind in entity_inputs:
                self.assertIn(f"{kind}={entity_inputs[kind]}", preflight)
                self.assertIn(f"{kind}={entity_inputs[kind]}", ingestion)

    def test_rejects_manifest_missing_required_entity_dump(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "download-manifest.json").write_text(json.dumps({
                "json_snapshot": "json",
                "canonical_snapshot": "canonical",
                "pipeline_inputs": {
                    "canonical_metadata": "missing",
                    "canonical_release_map": "missing",
                    "canonical_recording_map": "missing",
                    "release_jsonl": "missing",
                    "entity_inputs": {},
                },
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "entity inputs"):
                pipeline_arguments(root)


if __name__ == "__main__":
    unittest.main()
