import unittest
from pathlib import Path


class ScopedDiscogsWorkflowTests(unittest.TestCase):
    def test_manual_workflow_targets_existing_linux_runner(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "stage-approved-discogs-dump.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("if: github.ref == 'refs/heads/main'", workflow)
        self.assertIn("runs-on: [self-hosted, Linux, X64, musicbrainz-shadow]", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertIn("python3 scripts/run_discogs_family_pipeline.py", workflow)
        self.assertIn("group: scoped-discogs-dump-stage-${{ github.run_id }}", workflow)
        self.assertIn("Upload derived family review outputs", workflow)
        self.assertNotIn("Get-ChildItem", workflow)

    def test_workflow_has_two_explicit_inputs_and_no_directory_scan(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "stage-approved-discogs-dump.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("/mnt/e/MusicBrainzShadow/discogs-dumps/2026-12-01/discogs_20261201_releases.xml.gz", workflow)
        self.assertIn("/mnt/e/MusicBrainzShadow/discogs-dumps/2026-12-01/discogs_20261201_masters.xml.gz", workflow)
        self.assertIn("No directory listing or recursive search will be performed.", workflow)
        self.assertIn("python3 scripts/stage_scoped_discogs_masters.py", workflow)
        self.assertIn("python3 scripts/stage_scoped_discogs_dump.py", workflow)
        self.assertIn("python3 scripts/run_discogs_family_pipeline.py", workflow)
        self.assertIn("Runner workspace must not be on the E: data drive.", workflow)
        self.assertIn("actions/upload-artifact@", workflow)
        self.assertIn("discogs-jazz-family-review", workflow)
        self.assertLess(
            workflow.index("Verify runner workspace is outside the E: data mount"),
            workflow.index("Check out trusted main branch"),
        )


if __name__ == "__main__":
    unittest.main()
