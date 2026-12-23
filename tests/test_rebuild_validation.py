import unittest
from scripts.validate_rebuild_album import validate

class RebuildValidationTests(unittest.TestCase):
    def test_recording_date_is_not_required(self):
        row={"title":"A","artist":"B","primary_release_title":"Kind of Blue","earliest_release_year":"1959","composer":[{"name":"C","life_dates":"1900-1980"}],
             "duration_ms":100000,"personnel":[{"name":"D","life_dates":"1920-1990","instruments":["trumpet"]}],
             "spotify_track_id":"1234567890123456789012","recording_date":"not found yet"}
        report={"album":{"expected_original_tracks":1},"tracks":[row]}
        self.assertEqual(validate(report),[])
    def test_missing_spotify_id_blocks(self):
        report={"album":{"expected_original_tracks":1},"tracks":[{"title":"A"}]}
        self.assertTrue(any("spotify_track_id" in x for x in validate(report)))
    def test_duplicate_spotify_id_blocks(self):
        row={"title":"A","artist":"B","earliest_release_year":"1959","composer":[{"name":"C","life_dates":"1900-1980"}],
             "duration_ms":100000,"personnel":[{"name":"D","life_dates":"1920-1990","instruments":["trumpet"]}],
             "spotify_track_id":"1234567890123456789012"}
        report={"album":{"expected_original_tracks":2},"tracks":[row,row.copy()]}
        self.assertTrue(any("not unique" in x for x in validate(report)))

if __name__=="__main__": unittest.main()
