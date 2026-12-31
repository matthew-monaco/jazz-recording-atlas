import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import run_discogs_family_pipeline as pipeline


class DiscogsFamilyPipelineTests(unittest.TestCase):
    def test_builds_review_report_from_staged_jsonl_without_source_dump_access(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            derived = root / "atlas-derived"
            discogs_stage = derived / "discogs-2026-12-01"
            discogs_stage.mkdir(parents=True)
            releases = [
                {
                    "discogs_release_id": "1001",
                    "discogs_master_id": "77",
                    "title": "Kind of Blue",
                    "year": "1959",
                    "artists": [],
                    "labels": [],
                    "tracks": [{"order": 1, "position": "A1", "title": "So What", "duration_ms": 540000}],
                },
                {
                    "discogs_release_id": "1002",
                    "discogs_master_id": "77",
                    "title": "Kind of Blue",
                    "year": "1960",
                    "artists": [],
                    "labels": [],
                    "tracks": [{"order": 1, "position": "A1", "title": "So What", "duration_ms": 540000}],
                },
            ]
            release_jsonl = discogs_stage / "jazz-releases.jsonl"
            release_jsonl.write_text("".join(json.dumps(item) + "\n" for item in releases), encoding="utf-8")
            master_jsonl = discogs_stage / "jazz-masters.jsonl"
            master_jsonl.write_text(
                json.dumps({
                    "discogs_master_id": "77",
                    "main_release_discogs_id": "1001",
                    "title": "Kind of Blue",
                    "year": "1959",
                    "artists": [],
                    "genres": ["Jazz"],
                    "styles": ["Modal"],
                    "source_url": "https://www.discogs.com/master/77",
                }) + "\n",
                encoding="utf-8",
            )
            database = derived / "atlas.sqlite3"
            report_path = discogs_stage / "master-family-candidates.json"
            summary_path = derived / "family-pipeline-summary.json"
            jtd_archive = root / "jtd-empty.zip"
            with zipfile.ZipFile(jtd_archive, "w"):
                pass
            mb_release_csv = discogs_stage / "musicbrainz-release-export.csv"
            mb_track_csv = discogs_stage / "musicbrainz-release-track-export.csv"
            mb_recording_csv = discogs_stage / "musicbrainz-recording-export.csv"
            mb_recording_csv = discogs_stage / "musicbrainz-recording-export.csv"
            mb_release_csv.write_text("release_mbid,title,release_group_mbid,release_group_title,date,country,release_artist_credit,release_artist_credit_id,release_artist_credits_json,labels_json\n", encoding="utf-8")
            mb_track_csv.write_text("release_mbid,medium_position,track_position,printed_track_number,track_title,track_mbid,recording_mbid,recording_length_ms,track_artist_credit\n", encoding="utf-8")
            mb_recording_csv.write_text("recording_mbid,recording_title,recording_length_ms,recording_artist_credits_json,recording_artist_relations_json,recording_work_relations_json,recording_session_relations_json\n", encoding="utf-8")
            mb_recording_csv.write_text("recording_mbid,recording_title,recording_length_ms,recording_artist_credits_json,recording_artist_relations_json,recording_work_relations_json\n", encoding="utf-8")

            with patch.multiple(
                pipeline,
                DERIVED_ROOT=derived,
                DERIVED_DIR=discogs_stage,
                DATABASE=database,
                FAMILY_REPORT=report_path,
                SUMMARY=summary_path,
                RELEASE_JSONL=release_jsonl,
                MASTER_JSONL=master_jsonl,
                JTD_ARCHIVE=jtd_archive,
                MUSICBRAINZ_RELEASE_CSV=mb_release_csv,
                MUSICBRAINZ_TRACK_CSV=mb_track_csv,
                MUSICBRAINZ_RECORDING_CSV=mb_recording_csv,
                MUSICBRAINZ_RECORDING_CSV=mb_recording_csv,
            ):
                summary = pipeline.run()

            self.assertEqual(summary["status"], "completed")
            self.assertEqual(summary["releases_scanned"], 2)
            self.assertEqual(summary["recording_matches"], 0)
            self.assertEqual(summary["musicbrainz_recordings_available"], 0)
            self.assertEqual(summary["review_required_family_candidates"], 1)
            self.assertEqual(summary["automatic_family_verifications"], 0)
            self.assertEqual(summary["source_dump_access"], "Discogs staged JSONL, MusicBrainz PostgreSQL exports, and approved JTD metadata archive")
            report = json.loads(report_path.read_text(encoding="utf-8"))
            family = report["release_family_candidates"][0]
            self.assertEqual(family["discogs_master_id"], "77")
            self.assertEqual(family["mapped_discogs_main_release_candidate_ids"], [
                next(
                    release["release_id"] for release in family["releases"]
                    if release["discogs_release_id"] == "1001"
                )
            ])
            self.assertTrue(summary_path.is_file())
            self.assertTrue(database.is_file())

    def test_refuses_staged_jsonl_outside_runner_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            derived_root = root / "derived"
            derived_root.mkdir()
            source = root / "outside-workspace"
            source.mkdir(parents=True)
            release_jsonl = source / "jazz-releases.jsonl"
            master_jsonl = source / "jazz-masters.jsonl"
            release_jsonl.write_text("", encoding="utf-8")
            master_jsonl.write_text("", encoding="utf-8")
            with patch.multiple(
                pipeline,
                DERIVED_ROOT=derived_root,
                DATABASE=derived_root / "atlas.sqlite3",
                FAMILY_REPORT=derived_root / "family.json",
                SUMMARY=derived_root / "summary.json",
                RELEASE_JSONL=release_jsonl,
                MASTER_JSONL=master_jsonl,
            ):
                with self.assertRaisesRegex(ValueError, "inside the runner workspace"):
                    pipeline.validate_paths()


if __name__ == "__main__":
    unittest.main()
