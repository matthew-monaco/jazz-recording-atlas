import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.build_bulk_album_candidates import build_candidates


def write_rows(root, name, rows):
    path = root / (name + ".csv")
    if not rows:
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class BulkAlbumCandidateTests(unittest.TestCase):
    def test_groups_release_tracks_and_keeps_relationships_as_candidates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rec1 = "11111111-1111-4111-8111-111111111111"
            rec2 = "22222222-2222-4222-8222-222222222222"
            write_rows(root, "musicbrainz_recording_core", [
                {"recording_mbid":rec1,"recording_title":"A Tune","recording_length_ms":"180000","artist_credit_name":"Leader","isrcs":"USAAA"},
                {"recording_mbid":rec2,"recording_title":"B Tune","recording_length_ms":"200000","artist_credit_name":"Leader","isrcs":""},
            ])
            base = {
                "release_group_mbid":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                "release_group_title":"Example LP","release_group_primary_type":"Album",
                "release_mbid":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","release_title":"Example LP",
                "release_artist_credit":"Leader","release_date_year":"1960","release_date_month":"","release_date_day":"",
                "musicbrainz_release_first_release_year":"","musicbrainz_release_first_release_month":"",
                "musicbrainz_release_first_release_day":"","recording_title":"","track_title_as_issued":"",
                "track_artist_credit":"Leader","medium_position":"1","track_position":"1","label_name":"Label",
                "catalog_number":"ABC-1",
            }
            write_rows(root, "musicbrainz_recording_release_appearances", [
                dict(base,recording_mbid=rec1,recording_title="A Tune",track_title_as_issued="A Tune",track_position="1"),
                dict(base,recording_mbid=rec2,recording_title="B Tune",track_title_as_issued="B Tune",track_position="2"),
            ])
            work = {
                "recording_mbid":rec1,"artist_work_role":"composer","credited_artist_name":"Composer",
                "credited_artist_mbid":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","birth_year":"1900","death_year":"1970",
                "artist_disambiguation":"","work_title":"A Tune","work_source_url":"https://musicbrainz.org/work/1",
                "musicbrainz_source_url":"https://musicbrainz.org/recording/1",
            }
            write_rows(root, "musicbrainz_recording_work_credits", [
                work,
                dict(work,artist_work_role="lyricist",credited_artist_name="Lyricist",
                     credited_artist_mbid="dddddddd-dddd-4ddd-8ddd-dddddddddddd"),
            ])
            write_rows(root, "musicbrainz_recording_performers", [{
                "recording_mbid":rec1,"relationship_type":"instrument","artist_name":"Player",
                "artist_mbid":"eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee","birth_year":"1920","death_year":"1990",
                "artist_disambiguation":"","relationship_attributes":json.dumps([{"attribute_name":"trumpet"}]),
                "musicbrainz_relationship_row_id":"12","musicbrainz_source_url":"https://musicbrainz.org/recording/1",
            }])
            write_rows(root, "musicbrainz_spotify_recording_links", [{
                "recording_mbid":rec1,"spotify_track_id":"1234567890123456789012","spotify_url":"https://open.spotify.com/track/1234567890123456789012",
            }])
            result = build_candidates(root)
            self.assertEqual(result["album_count"],1)
            album = result["albums"][0]
            self.assertEqual(album["title"],"Example LP")
            self.assertEqual([x["title"] for x in album["tracks"]],["A Tune","B Tune"])
            self.assertEqual(album["tracks"][0]["composers"][0]["name"],"Composer")
            self.assertEqual(album["tracks"][0]["lyricist_status"],"credited")
            self.assertEqual(album["tracks"][0]["personnel_candidates"][0]["instrument_candidates"],["trumpet"])
            self.assertEqual(album["tracks"][0]["spotify_track_ids"],["1234567890123456789012"])
            self.assertEqual(album["tracks"][1]["lyricist_status"],"unknown")
            self.assertFalse(album["publication_ready"])
            self.assertGreater(album["missing_requirement_count"],0)


if __name__ == "__main__":
    unittest.main()
