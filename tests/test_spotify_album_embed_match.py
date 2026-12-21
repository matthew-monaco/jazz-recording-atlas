import json
import unittest

from scripts.spotify_album_embed_match import normalized_track_title, parse_album


class SpotifyAlbumEmbedMatchTests(unittest.TestCase):
    def test_normalizes_featured_artist_and_remaster_suffixes(self):
        self.assertEqual(normalized_track_title("So What (feat. John Coltrane & Bill Evans)"), "so what")
        self.assertEqual(normalized_track_title("Moanin' - Remastered 2013"), "moanin")
        self.assertEqual(normalized_track_title("Giant Steps - 2020 Remaster"), "giant steps")
        self.assertEqual(normalized_track_title("Waltz for Debby (take 2)"), "waltz for debby")
        self.assertEqual(normalized_track_title("Detour Ahead (take 2)"), "detour ahead")
        self.assertEqual(normalized_track_title("My Romance (take 1)"), "my romance")
        self.assertEqual(normalized_track_title("Blue Seven"), "blue 7")
        self.assertEqual(normalized_track_title("Better Get Hit In Your Soul - Instrumental"), "better git it in your soul")
        self.assertEqual(normalized_track_title("Self-Portrait In Three Colours"), "self portrait in three colors")

    def test_extracts_track_id_title_artist_and_duration_from_embed_state(self):
        payload = {
            "props": {
                "pageProps": {
                    "state": {
                        "data": {
                            "entity": {
                                "tracks": [
                                    {
                                        "uri": "spotify:track:3k5O0RKO6zEqu9JJ7JqxDX",
                                        "title": "Three to Get Ready",
                                        "subtitle": "The Dave Brubeck Quartet",
                                        "duration": 326546,
                                        "entityType": "track",
                                    }
                                ]
                            }
                        }
                    }
                }
            }
        }
        html = '<html><body><script id="__NEXT_DATA__" type="application/json">' + json.dumps(payload) + '</script></body></html>'
        tracks = parse_album(html)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["id"], "3k5O0RKO6zEqu9JJ7JqxDX")
        self.assertEqual(tracks[0]["name"], "Three to Get Ready")
        self.assertEqual(tracks[0]["artists"][0]["name"], "The Dave Brubeck Quartet")
        self.assertEqual(tracks[0]["duration_ms"], 326546)


if __name__ == "__main__":
    unittest.main()
