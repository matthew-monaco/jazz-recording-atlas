import unittest
from scripts.validate_rebuild_album import validate

class RebuildValidationTests(unittest.TestCase):
    def test_recording_date_is_not_required(self):
        row={"title":"A","artist":"B","primary_release_title":"Kind of Blue","earliest_release_year":"1959","composer":[{"name":"C","life_dates":"1900-1980"}],
             "duration_ms":100000,"personnel":[{"name":"D","life_dates":"1920-1990","instruments":["trumpet"]}],
             "spotify_track_id":"1234567890123456789012","recording_date":"not found yet","lyricist_status":"instrumental"}
        report={"album":{"title":"Kind of Blue","artist":"Miles Davis","expected_original_tracks":1},"tracks":[row]}
        self.assertEqual(validate(report),[])
    def test_recording_date_remains_optional_even_if_legacy_flag_is_set(self):
        row={"title":"A","artist":"B","primary_release_title":"Kind of Blue","earliest_release_year":"1959",
             "composer":[{"name":"C","life_dates":"1900-1980"}],"duration_ms":100000,
             "personnel":[{"name":"D","life_dates":"1920-1990","instruments":["trumpet"]}],
             "lyricist_status":"instrumental","recording_date":"not found yet"}
        report={"album":{"title":"Kind of Blue","artist":"Miles Davis","expected_original_tracks":1,"require_recording_date":True},"tracks":[row]}
        self.assertEqual(validate(report),[])

    def test_bonus_tracks_do_not_change_original_programme_count(self):
        base={"title":"A","artist":"B","primary_release_title":"Kind of Blue","earliest_release_year":"1959",
              "composer":[{"name":"C","life_dates":"1900-1980"}],"duration_ms":100000,
              "personnel":[{"name":"D","life_dates":"1920-1990","instruments":["trumpet"]}],
              "spotify_track_id":"1234567890123456789012","recording_mbid":"original","lyricist_status":"instrumental"}
        bonus=dict(base,title="Flamenco Sketches (alternate take)",spotify_track_id="2234567890123456789012",
                   recording_mbid="bonus",is_bonus=True,from_release_label="from 1997 rerelease",first_appearance_year="1997")
        report={"album":{"title":"Kind of Blue","artist":"Miles Davis","expected_original_tracks":1},"original_track_count":1,"tracks":[base,bonus],
                "release_history":{"bonus_track_candidates":[{"recording_mbid":"bonus"}],"duplicate_candidates":[]}}
        self.assertEqual(validate(report),[])
    def test_expected_total_track_count_includes_bonus_tracks(self):
        report={"album":{"expected_total_tracks":3},"tracks":[{"title":"one"},{"title":"two"}]}
        errors=validate(report)
        self.assertTrue(any("Expected 3 total tracks" in error for error in errors))
    def test_missing_spotify_id_does_not_block(self):
        row={"title":"A","artist":"B","primary_release_title":"Kind of Blue","earliest_release_year":"1959",
             "composer":[{"name":"C","life_dates":"1900-1980"}],"duration_ms":100000,
             "personnel":[{"name":"D","life_dates":"1920-1990","instruments":["trumpet"]}],
             "lyricist_status":"instrumental"}
        report={"album":{"title":"Kind of Blue","artist":"Miles Davis","expected_original_tracks":1},"tracks":[row]}
        self.assertEqual(validate(report),[])
    def test_duplicate_spotify_id_does_not_block(self):
        row={"title":"A","artist":"B","earliest_release_year":"1959","composer":[{"name":"C","life_dates":"1900-1980"}],
             "duration_ms":100000,"personnel":[{"name":"D","life_dates":"1920-1990","instruments":["trumpet"]}],
             "spotify_track_id":"1234567890123456789012"}
        report={"album":{"title":"Kind of Blue","artist":"Miles Davis","expected_original_tracks":2},"tracks":[row,row.copy()]}
        self.assertFalse(any("Spotify" in x for x in validate(report)))

if __name__=="__main__": unittest.main()
