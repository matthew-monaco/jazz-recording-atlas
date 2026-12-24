import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import download_musicbrainz_snapshots as downloader


class MusicBrainzSnapshotDownloaderTests(unittest.TestCase):
    def test_sha256_verification_accepts_matching_file(self):
        payload = b"snapshot bytes"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.tar.xz"
            path.write_bytes(payload)
            downloader.verify(path, hashlib.sha256(payload).hexdigest())

    def test_sha256_verification_rejects_corrupt_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.tar.xz"
            path.write_bytes(b"corrupt")
            with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
                downloader.verify(path, hashlib.sha256(b"expected").hexdigest())

    def test_completed_partial_download_is_promoted_without_network_request(self):
        payload = b"complete snapshot archive"
        expected = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "snapshot.tar.xz"
            partial = destination.with_name(destination.name + ".partial")
            partial.write_bytes(payload)
            with patch.object(downloader, "run") as run:
                downloader.download("https://example.invalid/snapshot.tar.xz", destination, expected)
            run.assert_not_called()
            self.assertEqual(destination.read_bytes(), payload)
            self.assertFalse(partial.exists())

    def test_existing_verified_archive_is_not_downloaded_again(self):
        payload = b"verified snapshot archive"
        expected = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "snapshot.tar.xz"
            destination.write_bytes(payload)
            with patch.object(downloader, "run") as run:
                downloader.download("https://example.invalid/snapshot.tar.xz", destination, expected)
            run.assert_not_called()
            self.assertEqual(destination.read_bytes(), payload)


if __name__ == "__main__":
    unittest.main()
