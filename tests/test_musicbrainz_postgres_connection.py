import unittest

from scripts.musicbrainz_postgres_connection import connection_config


class MusicBrainzPostgresConnectionTests(unittest.TestCase):
    def test_libpq_variables_are_used(self):
        config, used = connection_config({
            "PGHOST": "db.internal",
            "PGPORT": "5433",
            "PGUSER": "musicbrainz",
            "PGPASSWORD": "secret",
            "PGDATABASE": "musicbrainz_db",
        })
        self.assertEqual(config, {
            "host": "db.internal",
            "port": 5433,
            "user": "musicbrainz",
            "password": "secret",
            "dbname": "musicbrainz_db",
        })
        self.assertIn("PGHOST", used)

    def test_common_docker_variables_map_to_tcp_localhost(self):
        config, used = connection_config({
            "POSTGRES_USER": "musicbrainz",
            "POSTGRES_PASSWORD": "secret",
            "POSTGRES_DB": "musicbrainz_db",
            "POSTGRES_PORT": "5432",
        })
        self.assertEqual(config["host"], "127.0.0.1")
        self.assertEqual(config["user"], "musicbrainz")
        self.assertEqual(config["password"], "secret")
        self.assertEqual(config["dbname"], "musicbrainz_db")
        self.assertIn("POSTGRES_USER", used)

    def test_database_url_is_passed_through_without_logging_value(self):
        url = "postgresql://user:secret@db.internal:5432/musicbrainz"
        config, used = connection_config({"DATABASE_URL": url})
        self.assertEqual(config, url)
        self.assertEqual(used, ("DATABASE_URL",))

    def test_missing_settings_reports_names_not_values(self):
        with self.assertRaises(RuntimeError) as raised:
            connection_config({"MUSICBRAINZ_DUMP_ROOT": "/private/path"})
        message = str(raised.exception)
        self.assertIn("MUSICBRAINZ_DUMP_ROOT", message)
        self.assertNotIn("/private/path", message)


if __name__ == "__main__":
    unittest.main()
