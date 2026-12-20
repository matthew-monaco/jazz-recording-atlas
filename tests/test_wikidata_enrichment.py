"""Tests Wikidata identity and life-date enrichment, source provenance, and API-client behavior."""

import sqlite3
import unittest
from unittest.mock import Mock, patch

from scripts.enrich_wikidata import (
    ENDPOINT, SOURCE_ID, WikidataClient, build_query, enrich,
    normalize_wikidata_date, precision_name,
)


class WikidataEnrichmentTests(unittest.TestCase):
    def test_normalizes_wikidata_time_values_using_precision(self):
        self.assertEqual(normalize_wikidata_date("+1926-05-26T00:00:00Z", "9"), "1926-05-26")
        self.assertEqual(normalize_wikidata_date("+1926-05-00T00:00:00Z", "10"), "1926-05")
        self.assertEqual(normalize_wikidata_date("+1926-00-00T00:00:00Z", "11"), "1926")
        self.assertIsNone(normalize_wikidata_date(None, "11"))

    def test_precision_mapping(self):
        self.assertEqual(precision_name("9"), "day")
        self.assertEqual(precision_name("10"), "month")
        self.assertEqual(precision_name("11"), "year")
        self.assertEqual(precision_name("0"), "unknown")

    def test_query_uses_musicbrainz_artist_identifiers(self):
        query = build_query(["abc-123", "def-456"])
        self.assertIn("wdt:P434", query)
        self.assertIn('"abc-123"', query)
        self.assertIn("wikibase:timePrecision", query)

    def test_client_uses_v2_post_api(self):
        client = WikidataClient()
        response = Mock(status_code=200, headers={})
        response.json.return_value = {"results": {"bindings": []}}
        client.session.post = Mock(return_value=response)
        with patch("scripts.enrich_wikidata.time.sleep"):
            self.assertEqual(client.lookup(["mbid-1"]), [])
        args, kwargs = client.session.post.call_args
        self.assertEqual(args[0], ENDPOINT)
        self.assertEqual(kwargs["params"], {"timeout": "50s"})
        self.assertEqual(kwargs["headers"]["Content-Type"], "application/sparql-query")
        self.assertIn('"mbid-1"', kwargs["data"])

    def test_retry_after_header_is_honored(self):
        response = Mock(headers={"Retry-After": "7"})
        self.assertEqual(WikidataClient._retry_after(response), 7.0)

    def test_enrichment_fills_missing_dates_and_preserves_existing_conflicts(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE source (
                id TEXT PRIMARY KEY, name TEXT, source_type TEXT, url TEXT,
                license_name TEXT, terms_url TEXT, attribution_text TEXT, notes TEXT
            );
            CREATE TABLE person (
                id TEXT PRIMARY KEY, canonical_name TEXT, musicbrainz_id TEXT,
                birth_date TEXT, birth_precision TEXT DEFAULT 'unknown',
                death_date TEXT, death_precision TEXT DEFAULT 'unknown',
                wikidata_id TEXT
            );
            CREATE TABLE external_identifier (
                id TEXT PRIMARY KEY, entity_type TEXT, entity_id TEXT,
                namespace TEXT, external_id TEXT, source_id TEXT,
                UNIQUE(namespace, external_id)
            );
            CREATE TABLE source_assertion (
                id TEXT PRIMARY KEY, entity_type TEXT, entity_id TEXT,
                field_name TEXT, asserted_value TEXT, source_id TEXT,
                source_url TEXT, confidence TEXT, assertion_status TEXT, notes TEXT
            );
        """)
        db.execute(
            "INSERT INTO person(id,canonical_name,musicbrainz_id,birth_date) VALUES(?,?,?,?)",
            ("p1", "Louis Armstrong", "mbid-1", "1901-08-04"),
        )
        db.execute(
            "INSERT INTO person(id,canonical_name,musicbrainz_id) VALUES(?,?,?)",
            ("p2", "Miles Davis", "mbid-2"),
        )
        class FakeClient:
            def lookup(self, _mbids):
                return [
                    {"mbid": {"value": "https://musicbrainz.org/artist/mbid-1"},
                     "item": {"value": "http://www.wikidata.org/entity/Q1"},
                     "birth": {"value": "+1901-08-04T00:00:00Z"},
                     "birthPrecision": {"value": "11"},
                     "death": {"value": "+1971-07-06T00:00:00Z"},
                     "deathPrecision": {"value": "11"}},
                    {"mbid": {"value": "https://musicbrainz.org/artist/mbid-2"},
                     "item": {"value": "http://www.wikidata.org/entity/Q2"},
                     "birth": {"value": "+1926-05-26T00:00:00Z"},
                     "birthPrecision": {"value": "11"},
                     "death": {"value": "+1991-09-28T00:00:00Z"},
                     "deathPrecision": {"value": "11"}},
                ]
        matched, updated = enrich(db, FakeClient(), batch_size=10)
        self.assertEqual((matched, updated), (2, 3))
        self.assertEqual(
            db.execute("SELECT birth_date,death_date,wikidata_id FROM person WHERE id='p1'").fetchone(),
            ("1901-08-04", "1971", "Q1"),
        )
        self.assertEqual(
            db.execute("SELECT birth_date,death_date,wikidata_id FROM person WHERE id='p2'").fetchone(),
            ("1926", "1991", "Q2"),
        )
        conflict = db.execute(
            "SELECT notes FROM source_assertion WHERE entity_id='p1' AND field_name='birth_date'"
        ).fetchone()[0]
        self.assertIn("Conflicts", conflict)
        self.assertIsNotNone(db.execute("SELECT id FROM source WHERE id=?", (SOURCE_ID,)).fetchone())


if __name__ == "__main__":
    unittest.main()
