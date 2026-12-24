import json
import unittest

from scripts.spotify_album_embed_match import duration_match_allowed, manifest_artist_names, manifest_title_aliases, normalized_track_title, parse_album, title_match_set


class SpotifyAlbumEmbedMatchTests(unittest.TestCase):
    def test_normalizes_featured_artist_and_remaster_suffixes(self):
        self.assertEqual(normalized_track_title("So What (feat. John Coltrane & Bill Evans)"), "so what")
        self.assertEqual(normalized_track_title("Moanin' - Remastered 2013"), "moanin")
        self.assertEqual(normalized_track_title("Giant Steps - 2020 Remaster"), "giant steps")
        self.assertEqual(normalized_track_title("Refuge - Rudy Van Gelder Edition/1999 Remaster"), "refuge")
        self.assertEqual(normalized_track_title("The Natives Are Restless Tonight - Rudy Van Gelder Edition/1999 Digital Remaster"), "the natives are restless tonight")
        self.assertEqual(normalized_track_title("Maiden Voyage - Remastered 1999/Rudy Van Gelder Edition"), "maiden voyage")
        self.assertEqual(normalized_track_title("Something Sweet, Something Tender - Remastered 1998/Rudy Van Gelder Edition"), "something sweet something tender")
        self.assertEqual(normalized_track_title("Cute - Rudy Van Gelder Edition"), "cute")
        self.assertEqual(normalized_track_title("Idle Moments - Rudy Van Gelder Edition / Remastered 1999"), "idle moments")
        self.assertEqual(normalized_track_title("Jean De Fleur - Rudy Van Gelder Edition / Remastered 1999"), "jean de fleur")
        self.assertEqual(normalized_track_title("Les - Rudy Van Gelder Remaster"), "les")
        self.assertEqual(normalized_track_title("Waltz for Debby (take 2)"), "waltz for debby")
        self.assertEqual(normalized_track_title("Detour Ahead (take 2)"), "detour ahead")
        self.assertEqual(normalized_track_title("My Romance (take 1)"), "my romance")
        self.assertEqual(normalized_track_title("Blue Seven"), "blue 7")
        self.assertEqual(normalized_track_title("Better Get Hit In Your Soul - Instrumental"), "better git it in your soul")
        self.assertEqual(normalized_track_title("Self-Portrait In Three Colours"), "self portrait in three colors")


    def test_explicit_duration_exception_requires_exact_pinned_album_position(self):
        album = {
            "spotify_duration_tolerance_by_track": {
                "Saeta": {
                    "tolerance_ms": 40000,
                    "reason": "Exact title and artist on the pinned original album embed; track position is identical.",
                }
            }
        }
        accepted, note = duration_match_allowed(300000, 335506, album, "Saeta", 4, 4)
        self.assertTrue(accepted)
        self.assertIn("Explicit manifest duration exception", note)
        rejected, _ = duration_match_allowed(300000, 335506, album, "Saeta", 4, 3)
        self.assertFalse(rejected)



    def test_sid_ahead_duration_exception_is_limited_to_original_track_position(self):
        album = {
            "spotify_duration_tolerance_by_track": {
                "Sid's Ahead": {
                    "tolerance_ms": 15000,
                    "reason": "Exact pinned original mono-album title, artist, and position.",
                }
            }
        }
        accepted, note = duration_match_allowed(
            782000, 792620, album, "Sid's Ahead", 2, 2
        )
        self.assertTrue(accepted)
        self.assertIn("Explicit manifest duration exception", note)
        rejected, _ = duration_match_allowed(
            782000, 792620, album, "Sid's Ahead", 2, 3
        )
        self.assertFalse(rejected)

    def test_original_porgy_track_duration_exception_rejects_bonus_take_position(self):
        album = {
            "spotify_duration_tolerance_by_track": {
                "I Loves You, Porgy": {
                    "tolerance_ms": 30000,
                    "reason": "The pinned original-album embed places the original take at track position 12 and a separate bonus take at position 14.",
                }
            }
        }
        accepted, note = duration_match_allowed(
            247000, 219440, album, "I Loves You, Porgy", 12, 12
        )
        self.assertTrue(accepted)
        self.assertIn("exact original album track position", note)
        rejected, _ = duration_match_allowed(
            247000, 219440, album, "I Loves You, Porgy", 12, 14
        )
        self.assertFalse(rejected)

    def test_duration_exception_is_not_applied_without_manifest_evidence(self):
        accepted, note = duration_match_allowed(782000, 792620, {}, "Sid's Ahead", 2, 2)
        self.assertFalse(accepted)
        self.assertIsNone(note)

    def test_manifest_artist_aliases_are_explicit_and_album_scoped(self):
        manifest = {"spotify_artist_aliases": ["Charles Mingus"]}
        self.assertEqual(
            manifest_artist_names("Charlie Mingus", manifest),
            ["charlie mingus", "charles mingus"],
        )

    def test_manifest_alias_lookup_accepts_single_string_alias_values(self):
        manifest = {
            "spotify_title_aliases": {
                "The Cape Verdean Blues": "The Cape Verdean Blues - Rudy Van Gelder Edition / 2003 Remastered",
            }
        }
        aliases = manifest_title_aliases(manifest, "The Cape Verdean Blues")
        self.assertEqual(
            aliases,
            ["The Cape Verdean Blues - Rudy Van Gelder Edition / 2003 Remastered"],
        )
        self.assertIn(
            normalized_track_title(aliases[0]),
            title_match_set("The Cape Verdean Blues", aliases),
        )

    def test_manifest_alias_lookup_ignores_musicbrainz_punctuation_variants(self):
        manifest = {
            "spotify_title_aliases": {
                "Cryin' Blues": ["Cryin' Blues - Mono Audio"],
                "E's Flat Ah's Flat Too": ["E's Flat Ah's Flat Too - Mono Audio"],
            }
        }
        self.assertEqual(
            manifest_title_aliases(manifest, "Cryin’ Blues"),
            ["Cryin' Blues - Mono Audio"],
        )
        self.assertEqual(
            manifest_title_aliases(manifest, "E’s Flat, Ah’s Flat Too"),
            ["E's Flat Ah's Flat Too - Mono Audio"],
        )

    def test_manifest_aliases_match_black_saint_spotify_display_titles(self):
        aliases = title_match_set(
            "Track D: Trio and Group Dancers / Mode E: Single Solos and Group Dance / Mode F: Group and Solo Dance",
            ["Medley: Mode D-Trio and Group Dancers/Mode E- Single solos and Group Dance/ModeF-Group and Solo Dance"],
        )
        self.assertIn(normalized_track_title("Medley: Mode D-Trio and Group Dancers/Mode E- Single solos and Group Dance/ModeF-Group and Solo Dance"), aliases)
        self.assertIn(normalized_track_title("Track D: Trio and Group Dancers / Mode E: Single Solos and Group Dance / Mode F: Group and Solo Dance"), aliases)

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
