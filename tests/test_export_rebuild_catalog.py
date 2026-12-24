import unittest
from scripts.export_rebuild_catalog import build_catalog, validate_report, merge_recording


def report(album_id="kind-of-blue",recording_id="rec-1",title="So What",bonus=False):
    return {
        "publication_ready": True,
        "album":{"id":album_id,"title":"Kind of Blue","artist":"Miles Davis","expected_total_tracks":1,
                 "official_metadata_url":"https://milesdavis.com/example"},
        "original_release":{"id":"release-1","title":"Kind of Blue","date":"1959-08-17","release_group_id":"rg-1"},
        "musicbrainz_release_id":"release-1","original_track_count":1,
        "tracks":[{
            "recording_mbid":recording_id,"title":title,"composition_key":"so what","variant":None,
            "artist":"Miles Davis","artist_credits":[{"name":"Miles Davis"}],
            "primary_release_title":"Kind of Blue","earliest_release_year":"1959",
            "primary_release_date":"1959-08-17","composer":[{"name":"Miles Davis","life_dates":"1926-1991"}],
            "lyricist":[],"lyricist_status":"instrumental","duration_ms":545000,
            "personnel":[{"name":"Miles Davis","life_dates":"1926-1991","instruments":["trumpet"]}],
            "recording_date":"1959-03-02","spotify_track_id":"1234567890123456789012",
            "is_bonus":bonus,"from_release_label":"from 2008 rerelease" if bonus else None,
            "release_appearances":[{"release_id":"r2","title":"Kind of Blue","date":"2008-09-30","year":"2008","edition_type":"rerelease"}],
            "sources":[{"field":"title","source":"MusicBrainz","url":"https://musicbrainz.org/recording/rec-1"}]
        }]
    }


class ExportRebuildCatalogTests(unittest.TestCase):
    def test_reviewed_statuses_replace_stale_catalogue_flags(self):
        existing = {
            "id": "rec-1",
            "personnelStatus": "not_separately_credited",
            "personnelNote": "Old note claiming no take-specific credits.",
            "lyricistStatus": "unknown",
        }
        incoming = {
            "id": "rec-1",
            "personnelStatus": "credited",
            "personnelNote": None,
            "lyricistStatus": "instrumental",
        }
        merged = merge_recording(existing, incoming)
        self.assertEqual(merged["personnelStatus"], "credited")
        self.assertNotIn("personnelNote", merged)
        self.assertEqual(merged["lyricistStatus"], "instrumental")

    def test_exports_recordings_once_and_keeps_album_track_context(self):
        first=report()
        second=report(album_id="another-album",recording_id="rec-1",bonus=True)
        catalog=build_catalog([first,second])
        self.assertEqual(len(catalog["recordings"]),1)
        self.assertEqual(len(catalog["albums"]),2)
        self.assertFalse(catalog["albums"][0]["tracklist"][0]["isBonus"] if catalog["albums"][0]["id"]=="kind-of-blue" else catalog["albums"][1]["tracklist"][0]["isBonus"])
        bonus_album=next(x for x in catalog["albums"] if x["id"]=="another-album")
        self.assertTrue(bonus_album["tracklist"][0]["isBonus"])
        self.assertEqual(bonus_album["tracklist"][0]["fromReleaseLabel"],"from 2008 rerelease")

    def test_exports_brief_album_display_note(self):
        data=report()
        data["album"]["display_note"]="The original LP combines Pursuance and Psalm as one track."
        catalog=build_catalog([data])
        self.assertEqual(catalog["albums"][0]["displayNote"],"The original LP combines Pursuance and Psalm as one track.")

    def test_exports_source_backed_track_flags_to_album_track_entries(self):
        data=report()
        data["album"]["track_flag_overrides"]={"So What":["false_start","spoken_intro"]}
        catalog=build_catalog([data])
        self.assertEqual(catalog["albums"][0]["tracklist"][0]["flags"],["false_start","spoken_intro"])

    def test_also_appears_on_is_chronological_and_deduplicated(self):
        data=report()
        data["tracks"][0]["release_appearances"]=[
            {"title":"Kind of Blue","date":"2008-09-30","year":"2008"},
            {"title":"Kind of Blue","date":"2008-10-01","year":"2008"},
            {"title":"Kind of Blue","date":"2015-01-01","year":"2015"}]
        catalog=build_catalog([data])
        appearances=catalog["recordings"][0]["releaseAppearances"]
        self.assertEqual([x["year"] for x in appearances],["2008","2015"])

    def test_rejects_incomplete_or_unpublished_reports(self):
        data=report()
        data["tracks"][0]["spotify_track_id"]=""
        self.assertFalse(any("Spotify" in x for x in validate_report(data)))
        data["publication_ready"]=False
        self.assertTrue(any("publication-ready" in x for x in validate_report(data)))
    def test_unknown_lyricist_status_blocks_publication(self):
        data=report()
        data["tracks"][0]["lyricist_status"]="unknown"
        self.assertTrue(any("lyricist status is unknown" in x for x in validate_report(data)))

    def test_missing_spotify_does_not_block_publication(self):
        data=report()
        data["tracks"][0]["spotify_track_id"]=""
        self.assertEqual(validate_report(data),[])

    def test_rejects_unknown_track_flags(self):
        data=report()
        data["tracks"][0]["flags"]=["not-a-real-flag"]
        self.assertTrue(any("invalid track flags" in x for x in validate_report(data)))

    def test_normalizes_nested_instrument_entities_for_personnel(self):
        data=report()
        data["tracks"][0]["personnel"]=[
            {"name":"Miles Davis","life_dates":"1926-1991","instruments":[
                {"instrument":{"id":"x","name":"trumpet"}},
                {"name":{"name":"flugelhorn"}},
                {"label":"trumpet"},
                {"value":"cornet"},
                {"displayName":"soprano saxophone"},
                {"instrument":{"text":"bass clarinet"}},
                {"name":"[object Object]"}]}
        ]
        catalog=build_catalog([data])
        self.assertEqual(catalog["recordings"][0]["personnel"][0]["instruments"],["trumpet","flugelhorn","cornet","soprano saxophone","bass clarinet"])

    def test_explicitly_uncredited_alternate_take_still_needs_personnel(self):
        data=report()
        track=data["tracks"][0]
        track.update({
            "is_bonus":True,
            "variant":"alternate take",
            "from_release_label":"2009 50th Anniversary Edition",
            "personnel":[],
            "personnel_status":"not_separately_credited",
            "personnel_note":"No take-specific performer credits were found; no lineup inferred.",
        })
        self.assertTrue(any("missing track-specific personnel" in x for x in validate_report(data)))
        with self.assertRaises(ValueError):
            build_catalog([data])

    def test_documented_non_composition_exports_without_variant_flag(self):
        data=report()
        track=data["tracks"][0]
        track.update({"composer":[],"composer_status":"not_a_composition",
                      "composer_note":"Spoken announcement, not a musical composition.",
                      "variant":None})
        self.assertEqual(validate_report(data),[])
        catalog=build_catalog([data])
        self.assertEqual(catalog["recordings"][0]["composer"],[])
        self.assertEqual(catalog["recordings"][0]["composerStatus"],"not_a_composition")

    def test_spoken_introduction_exports_explicit_no_composer_note(self):
        data=report()
        track=data["tracks"][0]
        track.update({
            "is_bonus":True,"variant":"spoken introduction",
            "from_release_label":"2002 Deluxe Edition","first_appearance_year":"2002",
            "composer":[],"composer_status":"not_a_composition",
            "composer_note":"Spoken introduction, not a musical composition; no composer is assigned.",
            "personnel":[{"name":"André Francis","life_dates":"1925-2019","instruments":["spoken introduction"]}],
        })
        self.assertEqual(validate_report(data),[])
        recording=build_catalog([data])["recordings"][0]
        self.assertEqual(recording["composer"],[])
        self.assertEqual(recording["composerStatus"],"not_a_composition")
        self.assertIn("not a musical composition",recording["composerNote"])

    def test_rejects_people_without_life_dates(self):
        data=report()
        data["tracks"][0]["personnel"][0]["life_dates"]=None
        self.assertTrue(any("missing life dates" in x for x in validate_report(data)))


if __name__=="__main__":
    unittest.main()
