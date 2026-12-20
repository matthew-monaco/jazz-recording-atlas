"""Ensures the Vinyl Standard bulk importer remains disabled until reuse rights are confirmed."""

import contextlib
import io
import unittest

from scripts.ingest_vinyl_standard import BULK_IMPORT_ENABLED, main


class VinylStandardIngestionGateTests(unittest.TestCase):
    def test_bulk_ingestion_is_disabled_without_reuse_permission(self):
        self.assertFalse(BULK_IMPORT_ENABLED)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = main()
        self.assertEqual(result, 0)
        self.assertIn("No network request was made", output.getvalue())


if __name__ == "__main__":
    unittest.main()
