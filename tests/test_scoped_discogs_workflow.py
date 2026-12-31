import unittest
from pathlib import Path


class ScopedDiscogsWorkflowTests(unittest.TestCase):
    def test_manual_workflow_is_limited_to_trusted_custom_runner(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "stage-approved-discogs-dump.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("if: github.ref == 'refs/heads/main'", workflow)
        self.assertIn("runs-on: [self-hosted, Windows, X64, atlas-dumps]", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertNotIn("musicbrainz-shadow", workflow)

    def test_workflow_has_two_explicit_inputs_and_no_directory_scan(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "stage-approved-discogs-dump.yml"
        ).read_text(encoding="utf-8")
        self.assertIn(
            r"E:\MusicBrainzShadow\discogs-dumps\2026-12-01\discogs_20261201_releases.xml.gz",
            workflow,
        )
        self.assertIn(
            r"E:\MusicBrainzShadow\discogs-dumps\2026-12-01\discogs_20261201_masters.xml.gz",
            workflow,
        )
        self.assertNotIn("Get-ChildItem", workflow)
        self.assertNotIn("Get-ChildItem -Recurse", workflow)
        self.assertNotIn("Get-ChildItem E:", workflow)
        self.assertIn("No directory listing or recursive search will be performed.", workflow)
        self.assertIn("python scripts/run_discogs_family_pipeline.py", workflow)
        self.assertIn("$env:RUNNER_WORKSPACE", workflow)
        self.assertIn("Runner workspace must not be inside the Discogs dump container.", workflow)
        self.assertIn("Derived output must not be inside the Discogs dump container.", workflow)
        self.assertIn("Runner workspace and derived output must be separate directories.", workflow)
        self.assertLess(
            workflow.index("Verify runner workspace and derived output are outside dump container"),
            workflow.index("Check out trusted main branch"),
        )


if __name__ == "__main__":
    unittest.main()
