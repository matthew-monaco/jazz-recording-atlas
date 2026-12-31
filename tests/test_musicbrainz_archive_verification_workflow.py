import unittest
from pathlib import Path


class MusicBrainzArchiveVerificationWorkflowTests(unittest.TestCase):
    def test_manual_workflow_targets_existing_linux_runner(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github" / "workflows" / "verify-approved-musicbrainz-archive.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("if: github.ref == 'refs/heads/main'", workflow)
        self.assertIn("runs-on: [self-hosted, Linux, X64, musicbrainz-shadow]", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertIn("python3 scripts/verify_musicbrainz_release_archive.py", workflow)
        self.assertIn("Verify runner workspace is outside the approved data drive", workflow)
        self.assertIn("Upload verification summary only", workflow)
        self.assertNotIn("find ", workflow)
        self.assertNotIn("/mnt/e/MusicBrainzDumps", workflow)


if __name__ == "__main__":
    unittest.main()
