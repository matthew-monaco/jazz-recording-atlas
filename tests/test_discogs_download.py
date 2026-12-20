"""Tests Discogs dump download helpers, streaming behavior, and retry/error handling."""

import gzip
import io
import unittest
from datetime import date
from unittest.mock import Mock, patch

from scripts.ingest_discogs import (
    discogs_dump_url, discogs_dump_url_candidates, dump_date_candidates, open_discogs_dump,
)


class FakeRaw(io.BytesIO):
    decode_content = False


class FakeResponse:
    def __init__(self, payload=b"", status=200):
        self.status_code = status
        self.headers = {"Content-Length": str(len(payload))}
        self.raw = FakeRaw(payload)
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def close(self):
        self.closed = True


class DiscogsDumpDownloadTests(unittest.TestCase):
    def test_dump_url_uses_official_monthly_s3_object(self):
        self.assertEqual(
            discogs_dump_url(date(2026, 12, 1)),
            "https://data.discogs.com/?download=data%2F2026%2Fdiscogs_20261201_releases.xml.gz",
        )

    def test_url_candidates_include_cloudflare_and_official_s3_bucket(self):
        self.assertEqual(
            discogs_dump_url_candidates(date(2026, 12, 1)),
            [
                "https://data.discogs.com/?download=data%2F2026%2Fdiscogs_20261201_releases.xml.gz",
                "https://discogs-data-dumps.s3.us-west-2.amazonaws.com/data/2026/discogs_20261201_releases.xml.gz",
            ],
        )

    def test_current_and_previous_month_candidates(self):
        self.assertEqual(
            dump_date_candidates(date(2026, 12, 17)),
            [date(2026, 12, 1), date(2026, 11, 1)],
        )

    def test_streams_gzip_response_without_materializing_file(self):
        payload = b"<releases><release id='1'/></releases>"
        response = FakeResponse(gzip.compress(payload))
        session = Mock()
        session.headers = {}
        session.get.return_value = response
        with patch("scripts.ingest_discogs.requests.Session", return_value=session):
            with open_discogs_dump(dump_date="20261201") as stream:
                self.assertEqual(stream.read(), payload)
        self.assertTrue(response.closed)
        session.get.assert_called_once_with(
            discogs_dump_url(date(2026, 12, 1)),
            stream=True,
            timeout=(20, 300),
        )

    def test_falls_back_to_s3_when_cloudflare_returns_forbidden(self):
        blocked = FakeResponse(status=403)
        good = FakeResponse(gzip.compress(b"<releases/>"))
        session = Mock()
        session.headers = {}
        session.get.side_effect = [blocked, good]
        with patch("scripts.ingest_discogs.requests.Session", return_value=session):
            with open_discogs_dump(dump_date="20261201") as stream:
                self.assertEqual(stream.read(), b"<releases/>")
        self.assertEqual(session.get.call_count, 2)
        self.assertTrue(blocked.closed)
        self.assertTrue(good.closed)
        self.assertEqual(
            session.get.call_args_list[1].args[0],
            "https://discogs-data-dumps.s3.us-west-2.amazonaws.com/data/2026/discogs_20261201_releases.xml.gz",
        )

    def test_falls_back_to_previous_month_when_current_dump_is_missing(self):
        missing = FakeResponse(status=404)
        good = FakeResponse(gzip.compress(b"<releases/>"))
        session = Mock()
        session.headers = {}
        missing_s3 = FakeResponse(status=404)
        session.get.side_effect = [missing, missing_s3, good]
        with patch("scripts.ingest_discogs.requests.Session", return_value=session):
            with open_discogs_dump() as stream:
                self.assertEqual(stream.read(), b"<releases/>")
        self.assertEqual(session.get.call_count, 3)
        self.assertTrue(missing.closed)
        self.assertTrue(missing_s3.closed)
        self.assertTrue(good.closed)


if __name__ == "__main__":
    unittest.main()
