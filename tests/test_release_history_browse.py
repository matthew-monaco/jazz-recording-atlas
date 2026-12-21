import unittest

from scripts.ingest_release_history import browse_recording_releases


class RecordingReleaseBrowseTests(unittest.TestCase):
    def test_browses_by_recording_mbid_and_pages_using_returned_row_count(self):
        class Client:
            def __init__(self):
                self.calls = []

            def get(self, entity, params):
                self.calls.append((entity, dict(params)))
                if params["offset"] == 0:
                    return {
                        "release-count": 3,
                        "releases": [{"id": "release-a"}, {"id": "release-b"}],
                    }
                return {
                    "release-count": 3,
                    "releases": [{"id": "release-c"}],
                }

        client = Client()
        releases = browse_recording_releases(client, "recording-mbid", release_limit=2)

        self.assertEqual([r["id"] for r in releases], ["release-a", "release-b", "release-c"])
        self.assertEqual(len(client.calls), 2)
        self.assertTrue(all(entity == "release" for entity, _ in client.calls))
        self.assertTrue(all(params["recording"] == "recording-mbid" for _, params in client.calls))
        self.assertEqual([params["offset"] for _, params in client.calls], [0, 2])
        self.assertTrue(all("recordings+media+labels+artist-credits" == params["inc"]
                            for _, params in client.calls))


if __name__ == "__main__":
    unittest.main()
