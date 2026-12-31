import io
import lzma
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import verify_musicbrainz_release_archive as verifier


class MusicBrainzArchiveVerificationTests(unittest.TestCase):
    def make_archive(self) -> bytes:
        tar_buffer = io.BytesIO()
        with tarfile.open(fileobj=tar_buffer, mode="w") as archive:
            info = tarfile.TarInfo("release/README.txt")
            payload = b"MusicBrainz release snapshot fixture\n"
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
        return lzma.compress(tar_buffer.getvalue(), format=lzma.FORMAT_XZ)

    def test_verifies_complete_xz_tar_without_changing_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "release.tar.xz.partial"
            source.write_bytes(self.make_archive())
            summary = root / "artifacts" / "verification.json"
            with patch.object(verifier, "ARCHIVE", source):
                result = verifier.verify(source, summary)
            self.assertEqual(result["status"], "verified_complete")
            self.assertTrue(result["tar_first_header_valid"])
            self.assertTrue(result["file_unchanged_during_check"])
            self.assertTrue(source.is_file())
            self.assertTrue(summary.is_file())

    def test_rejects_truncated_xz_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "release.tar.xz.partial"
            source.write_bytes(self.make_archive()[:-12])
            with patch.object(verifier, "ARCHIVE", source):
                with self.assertRaisesRegex(ValueError, "did not reach its end marker"):
                    verifier.verify(source, root / "summary.json")

    def test_refuses_a_different_archive_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            approved = root / "release.tar.xz.partial"
            other = root / "other.tar.xz"
            approved.write_bytes(self.make_archive())
            other.write_bytes(self.make_archive())
            with patch.object(verifier, "ARCHIVE", approved):
                with self.assertRaisesRegex(ValueError, "other than the approved"):
                    verifier.verify(other, root / "summary.json")


if __name__ == "__main__":
    unittest.main()
