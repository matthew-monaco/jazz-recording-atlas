import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import download_musicbrainz_snapshots as downloader


class MusicBrainzSnapshotDownloaderTests(unittest.TestCase):
    def test_discovers_latest_json_and_canonical_snapshots_from_official_indexes(self):
        responses = [
            io.BytesIO(b"20261223-001001\\n"),
            io.BytesIO(
                b'<a href="musicbrainz-canonical-dump-20261217-080002/">'
                b'<a href="musicbrainz-canonical-dump-20261217-080003/">'
            ),
        ]
        with patch.object(downloader, "urlopen", side_effect=responses):
            self.assertEqual(
                downloader.discover_latest_snapshots(),
                ("20261223-001001", "20261217-080003"),
            )

    def test_rejects_invalid_json_latest_snapshot_label(self):
        with patch.object(downloader, "urlopen", return_value=io.BytesIO(b"not-a-snapshot")):
            with self.assertRaisesRegex(RuntimeError, "invalid snapshot label"):
                downloader.discover_latest_snapshots()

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

    def test_checksum_failure_discards_bad_partial_for_clean_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "snapshot.tar.xz"
            partial = destination.with_name(destination.name + ".partial")
            partial.write_bytes(b"corrupt full-length partial")
            with patch.object(downloader, "run"):
                with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
                    downloader.download("https://example.invalid/snapshot.tar.xz", destination, hashlib.sha256(b"expected").hexdigest())
            self.assertFalse(partial.exists())
            self.assertFalse(destination.exists())

    def test_json_extraction_is_atomic_and_records_source_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "release.tar.xz"
            archive.write_bytes(b"archive")
            destination = root / "release.jsonl"

            def extract(command, *, check, stdout):
                stdout.write(b'{"id":"fixture"}\n')

            with patch.object(downloader.subprocess, "run", side_effect=extract) as run:
                downloader.extract_json(archive, "mbdump/release", destination, "a" * 64)
            run.assert_called_once()
            self.assertEqual(destination.read_bytes(), b'{"id":"fixture"}\n')
            self.assertFalse(destination.with_name(destination.name + ".partial").exists())
            self.assertTrue(downloader.extraction_is_current(destination, "a" * 64, "mbdump/release"))

    def test_json_extraction_replaces_corrupt_or_wrong_snapshot_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "release.tar.xz"
            archive.write_bytes(b"archive")
            destination = root / "release.jsonl"
            destination.write_bytes(b"stale data")
            downloader.write_extraction_stamp(destination, "b" * 64, "mbdump/release")

            def extract(command, *, check, stdout):
                stdout.write(b'{"id":"new"}\n')

            with patch.object(downloader.subprocess, "run", side_effect=extract) as run:
                downloader.extract_json(archive, "mbdump/release", destination, "a" * 64)
            run.assert_called_once()
            self.assertEqual(destination.read_bytes(), b'{"id":"new"}\n')
            self.assertTrue(downloader.extraction_is_current(destination, "a" * 64, "mbdump/release"))

    def test_failed_json_extraction_does_not_leave_a_trusted_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "release.tar.xz"
            archive.write_bytes(b"archive")
            destination = root / "release.jsonl"

            def fail(command, *, check, stdout):
                stdout.write(b"truncated")
                raise downloader.subprocess.CalledProcessError(2, command)

            with patch.object(downloader.subprocess, "run", side_effect=fail):
                with self.assertRaises(downloader.subprocess.CalledProcessError):
                    downloader.extract_json(archive, "mbdump/release", destination, "a" * 64)
            self.assertFalse(destination.exists())
            self.assertFalse(destination.with_name(destination.name + ".partial").exists())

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
