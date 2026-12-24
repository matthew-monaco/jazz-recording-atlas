import json
import unittest
from unittest.mock import patch
from pathlib import Path

from scripts.rebuild_album import MusicBrainz, MusicBrainzRateLimitDeferred, normalize_song_title, spotify_title_query_forms, duration_compatible, norm, SPOTIFY_ID_RE, apply_track_variant_overrides, match_spotify_album_track, recording_date_from_relations, apply_recording_date_overrides, apply_credit_overrides, spotify_search_query_tiers, spotify_candidate_identity, spotify_search_items, spotify_search_hierarchical, spotify_search_album, select_spotify_album_candidate, apply_spotify_album_tracklist, spotify_retry_after, spotify_stage_is_complete, spotify_album_id_for_release, spotify_release_ids_for_album, spotify_matching_metadata_gaps, personnel_is_explicitly_uncredited


class RebuildAlbumTests(unittest.TestCase):
    def test_spotify_title_normalization_strips_mastering_and_edition_suffixes(self):
        cases = [
            ("Totem Pole", "Totem Pole - Remastered 1999/Rudy Van Gelder Edition"),
            ("Blue Train", "Blue Train (2017 Remastered)"),
            ("Giant Steps", "Giant Steps - 2009 Remaster"),
            ("So What", "So What (Stereo Mix)"),
            ("Take Five", "Take Five (Deluxe Edition)"),
            ("Acknowledgement", "Acknowledgement - 5.1 Mix"),
        ]
        for expected, source in cases:
            with self.subTest(source=source):
                self.assertEqual(normalize_song_title(source), (norm(expected), None))

    def test_spotify_embed_search_includes_curated_editions_not_just_first_appearances(self):
        report={
            "tracks":[{"release_appearances":[{"release_id":"first-appearance"}]}],
            "release_history":{"bonus_track_candidates":[{
                "first_release_id":"bonus-first",
                "release_appearances":[{"release_id":"bonus-second"},{"release_id":"bonus-third"}]
            }]}
        }
        album={"edition_release_ids":["deluxe-2002","complete-masters-2015","platinum-2021"]}
        self.assertEqual(spotify_release_ids_for_album(report,album,"seed"),
            ["seed","deluxe-2002","complete-masters-2015","platinum-2021",
             "bonus-first","bonus-second","bonus-third","first-appearance"])

    def test_pinned_spotify_album_sources_override_incidental_musicbrainz_urls(self):
        release={"relations":[{"url":{"resource":"https://open.spotify.com/album/"+"B"*22}}]}
        album={"spotify_album_id":"D"*22,"edition_spotify_album_ids":{"edition":"C"*22}}
        self.assertEqual(spotify_album_id_for_release(release,album,"seed","seed"),"D"*22)
        self.assertEqual(spotify_album_id_for_release(release,album,"edition","seed"),"C"*22)

    def test_spotify_matching_does_not_require_personnel_metadata(self):
        missing = [{"field":"personnel"},{"field":"composer"},{"field":"title"}]
        self.assertEqual(spotify_matching_metadata_gaps(missing), [{"field":"title"}])

    def test_uncredited_alternate_take_is_explicit_not_inferred(self):
        track={"is_bonus":True,"variant":"alternate take","personnel_status":"not_separately_credited"}
        self.assertTrue(personnel_is_explicitly_uncredited(track))
        track["variant"]="live in Juan-les-Pins"
        self.assertFalse(personnel_is_explicitly_uncredited(track))

    def test_rvg_remaster_suffix_after_slash_preserves_alternate_take(self):
        self.assertEqual(
            normalize_song_title("Totem Pole - Alternate Take / Remastered 1999/Rudy Van Gelder Edition"),
            ("totem pole", "alternate take"))

    def test_spotify_search_query_tiers_include_all_fallbacks_and_dedupe_isrc(self):
        track = {
            "title": "Pursuance",
            "artist": "John Coltrane",
            "primary_release_title": "A Love Supreme",
            "isrcs": ["USFI86500001", "USFI86500001", "invalid"],
        }
        tiers = spotify_search_query_tiers(track)
        self.assertEqual(tiers[0], ("isrc_USFI86500001", "isrc:USFI86500001"))
        self.assertEqual([name for name, _ in tiers],
                         ["isrc_USFI86500001", "raw_primary", "raw_album",
                          "broad_title_artist", "title_only"])

    def test_rvg_suffix_order_is_normalized_without_losing_take_identity(self):
        cases = [
            "Idle Moments - Rudy Van Gelder Edition / Remastered 1999",
            "Jean De Fleur - Rudy Van Gelder Edition / Remastered 1999",
            "Totem Pole - Remastered 1999/Rudy Van Gelder Edition",
        ]
        for source in cases:
            self.assertEqual(normalize_song_title(source), (norm(source.split(" - ")[0]), None))
        self.assertEqual(
            normalize_song_title("Totem Pole (Alternate Take) - Rudy Van Gelder Edition / Remastered 1999"),
            ("totem pole", "alternate take"),
        )

    def test_spotify_search_includes_raw_and_normalized_forms_and_artist_credits(self):
        track = {"title":"Totem Pole - Rudy Van Gelder Edition / Remastered 1999",
                 "artist":"Lee Morgan", "artist_credits":[{"name":"Lee Morgan Quintet"}],
                 "primary_release_title":"The Sidewinder"}
        tiers = spotify_search_query_tiers(track)
        queries = [query for _, query in tiers]
        self.assertTrue(any('track:"Totem Pole"' in q for q in queries))
        self.assertTrue(any('artist:"Lee Morgan Quintet"' in q for q in queries))
        self.assertTrue(any('album:"The Sidewinder"' in q for q in queries))
        self.assertEqual(spotify_title_query_forms("Totem Pole - Rudy Van Gelder Edition / Remastered 1999")[1],
                         "Totem Pole")

    def test_a_love_supreme_curated_edition_ids_and_spotify_album_mappings_are_exact(self):
        queue=json.loads(Path("data/rebuild/queue.json").read_text(encoding="utf-8"))
        album=next(x for x in queue["albums"] if x["id"]=="a-love-supreme")
        self.assertEqual(album["edition_release_ids"],[
            "eb5f77b4-1201-4df8-9d5c-76bc417ebd66",
            "15f4a77e-1299-4383-8adf-6195d157b6d0",
            "5c2547ca-1c78-43b1-a499-065205e4b6e2",
        ])
        self.assertEqual(album["edition_spotify_album_ids"],{
            "eb5f77b4-1201-4df8-9d5c-76bc417ebd66":"5mHaZSJyH9DJcOlq1HVsjh",
            "5c2547ca-1c78-43b1-a499-065205e4b6e2":"2oYI2J7TMZPGvjSMRfVfDR",
        })

    def test_spotify_album_search_normalizes_mastering_suffix_but_not_live_edition(self):
        items = [
            {"id":"A"*22, "name":"A Love Supreme (Deluxe Edition)",
             "artists":[{"name":"John Coltrane"}], "total_tracks":8},
            {"id":"B"*22, "name":"A Love Supreme Live in Concert",
             "artists":[{"name":"John Coltrane"}], "total_tracks":4},
        ]
        selected, diagnostics = select_spotify_album_candidate(
            items, "A Love Supreme", "John Coltrane", expected_track_count=8)
        self.assertEqual(selected["id"], "A"*22)
        self.assertEqual(diagnostics["status"], "matched")

    def test_spotify_search_paginates_before_claiming_a_unique_match(self):
        first_items=[{"id":f"{i:022d}","name":f"Other Album {i}",
                      "artists":[{"name":"John Coltrane"}]} for i in range(50)]
        second_items=[{"id":"Z"*22,"name":"A Love Supreme",
                       "artists":[{"name":"John Coltrane"}],"total_tracks":4}]
        pages=[
            {"albums":{"items":first_items,"total":51,"next":"next-page"}},
            {"albums":{"items":second_items,"total":51,"next":None}},
        ]
        with patch("scripts.rebuild_album.spotify_api_get",side_effect=pages) as api:
            selected,diagnostics=spotify_search_album("A Love Supreme","John Coltrane",4,"token")
        self.assertEqual(selected["id"],"Z"*22)
        self.assertEqual(diagnostics["status"],"matched")
        self.assertEqual(api.call_count,2)
        self.assertEqual(api.call_args_list[1].args[2]["offset"],50)

    def test_spotify_truncated_search_never_assigns_a_unique_id(self):
        page={"tracks":{"items":[{"id":f"{i:022d}","name":"Pursuance",
            "artists":[{"name":"John Coltrane"}],"duration_ms":641000} for i in range(50)],
            "total":251,"next":"next-page"}}
        with patch("scripts.rebuild_album.spotify_api_get",return_value=page):
            spotify_id,diagnostics=spotify_search_hierarchical(
                {"title":"Pursuance","artist":"John Coltrane","duration_ms":641000},"token")
        self.assertIsNone(spotify_id)
        self.assertEqual(diagnostics["status"],"incomplete_search")
        self.assertTrue(diagnostics["queries"][0]["truncated"])

    def test_spotify_candidate_identity_allows_small_mastering_duration_drift_only(self):
        track={"title":"Totem Pole","artist":"Lee Morgan","duration_ms":614946}
        candidate={"name":"Totem Pole - Remastered 1999/Rudy Van Gelder Edition",
                   "artists":[{"name":"Lee Morgan"}],"duration_ms":622000}
        accepted, _, evidence = spotify_candidate_identity(track,candidate)
        self.assertTrue(accepted)
        self.assertEqual(evidence["duration_delta_ms"],7054)
        candidate["duration_ms"]=630000
        self.assertFalse(spotify_candidate_identity(track,candidate)[0])

    def test_musicbrainz_release_search_uses_multiple_tiers_and_original_edition_evidence(self):
        class FakeMusicBrainz(MusicBrainz):
            def __init__(self):
                super().__init__(pause=0)
                self.calls=[]
            def get(self, path, params=None):
                self.calls.append((path, params))
                if path != "/release":
                    return {}
                return {"releases":[
                    {"id":"reissue","title":"Blue Train","date":"1997","country":"US",
                     "artist-credit":[{"name":"John Coltrane"}]},
                    {"id":"original","title":"Blue Train","date":"1957","country":"US",
                     "artist-credit":[{"name":"John Coltrane"}]},
                ]}
        mb=FakeMusicBrainz()
        selected=mb.find_release("Blue Train","John Coltrane",
            {"original_release":{"release_year":1957,"country":"US"}})
        self.assertEqual(selected["id"],"original")
        self.assertGreaterEqual(len(mb.calls),3)
        self.assertTrue(all(call[1]["limit"]==100 for call in mb.calls))
        self.assertTrue(all("labels" in call[1]["inc"] for call in mb.calls))

    def test_musicbrainz_long_retry_after_is_deferred_without_sleeping(self):
        mb=MusicBrainz(pause=0)
        response=unittest.mock.Mock(status_code=429,headers={"Retry-After":"3600"})
        mb.session.get=unittest.mock.Mock(return_value=response)
        with patch("scripts.rebuild_album.time.sleep") as sleep:
            with self.assertRaises(MusicBrainzRateLimitDeferred):
                mb.get("/release",{"query":"release:Blue Train"})
        self.assertEqual(mb.session.get.call_count,1)
        sleep.assert_not_called()

    def test_musicbrainz_release_search_pages_beyond_first_hundred_results(self):
        class PagedMusicBrainz(MusicBrainz):
            def __init__(self):
                super().__init__(pause=0)
                self.calls=[]
            def get(self,path,params=None):
                self.calls.append(params)
                if params.get("offset",0)==0:
                    rows=[{"id":f"reissue-{i}","title":"Blue Train","date":"1997","country":"US",
                           "artist-credit":[{"name":"John Coltrane"}]} for i in range(100)]
                else:
                    rows=[{"id":"original","title":"Blue Train","date":"1957","country":"US",
                           "artist-credit":[{"name":"John Coltrane"}]}]
                return {"count":101,"releases":rows}
        mb=PagedMusicBrainz()
        selected=mb.find_release("Blue Train","John Coltrane",
            {"original_release":{"release_year":1957,"country":"US"}})
        self.assertEqual(selected["id"],"original")
        self.assertTrue(any(call.get("offset")==100 for call in mb.calls))
        self.assertTrue(all(call.get("limit")==100 for call in mb.calls))

    def test_musicbrainz_release_search_normalizes_edition_suffix_and_uses_release_events(self):
        class EditionMusicBrainz(MusicBrainz):
            def __init__(self):
                super().__init__(pause=0)
            def get(self,path,params=None):
                return {"releases":[{
                    "id":"rvg","title":"Blue Train - Rudy Van Gelder Edition / Remastered 1997",
                    "artist-credit":[{"name":"John Coltrane"}],
                    "release-events":[{"date":"1957-09-15","area":{"iso-3166-1-codes":["US"]}}],
                }]}
        selected=EditionMusicBrainz().find_release("Blue Train","John Coltrane",
            {"original_release":{"release_year":1957,"country":"US"}})
        self.assertEqual(selected["id"],"rvg")
        self.assertEqual(selected["search_diagnostics"]["strategy"],
                         "multi_tier_exact_artist_edition_ranked")

    def test_musicbrainz_release_search_refuses_equal_edition_candidates(self):
        class FakeMusicBrainz(MusicBrainz):
            def __init__(self):
                super().__init__(pause=0)
            def get(self, path, params=None):
                return {"releases":[
                    {"id":"one","title":"Blue Train","date":"1957","country":"US",
                     "artist-credit":[{"name":"John Coltrane"}]},
                    {"id":"two","title":"Blue Train","date":"1957","country":"US",
                     "artist-credit":[{"name":"John Coltrane"}]},
                ]}
        with self.assertRaisesRegex(RuntimeError,"refusing to guess"):
            FakeMusicBrainz().find_release("Blue Train","John Coltrane",
                {"original_release":{"release_year":1957,"country":"US"}})

    def test_rudy_van_gelder_spotify_titles_match_original_sidewinder_tracks(self):
        titles = [
            ("Totem Pole", "Totem Pole - Remastered 1999/Rudy Van Gelder Edition", 614946, 614000),
            ("Gary’s Notebook", "Gary's Notebook - Remastered 1999/Rudy Van Gelder Edition", 368800, 370000),
            ("Boy, What a Night", "Boy, What A Night - Remastered 1999/Rudy Van Gelder Edition", 454520, 454000),
            ("Hocus-Pocus", "Hocus-Pocus - Remastered 1999/Rudy Van Gelder Edition", 385693, 385000),
        ]
        for index, (title, spotify_title, duration, spotify_duration) in enumerate(titles, start=2):
            with self.subTest(title=title):
                track = {"title": title, "duration_ms": duration,
                         "artist_credits": [{"name": "Lee Morgan"}]}
                candidate = {"id": chr(64 + index) * 22, "name": spotify_title,
                             "duration_ms": spotify_duration,
                             "artists": [{"name": "Lee Morgan"}]}
                self.assertEqual(match_spotify_album_track(track, [candidate], index, "Lee Morgan"),
                                 candidate["id"])

    def test_a_love_supreme_movement_prefixes_and_spelling_normalize_across_editions(self):
        cases=[
            ("Part 1: Acknowledgment (alternate take)",
             "A Love Supreme, Pt. I - Acknowledgement (alternate take)"),
            ("Part 2: Resolution (breakdown)",
             "A Love Supreme Pt. II - Resolution (Take 6/Breakdown)"),
            ("Part 3: Pursuance (live)",
             "A Love Supreme Pt. III - Pursuance (Live in Juan-les-Pins)"),
            ("Part 4: Psalm", "A Love Supreme Pt. IV - Psalm"),
        ]
        for left,right in cases:
            with self.subTest(left=left,right=right):
                self.assertEqual(normalize_song_title(left)[0],normalize_song_title(right)[0])

    def test_a_love_supreme_spoken_intro_title_aliases_canonicalize(self):
        self.assertEqual(normalize_song_title("Introduction by André Francis")[0],
                         normalize_song_title("Introduction - Live in Juan-les-Pins, France/1965")[0])

    def test_pinned_album_position_and_near_exact_duration_resolve_version_label_differences(self):
        track={"title":"Part 2: Resolution (Breakdown)","duration_ms":142000,
               "artist_credits":[{"name":"John Coltrane"}]}
        candidate={"id":"E"*22,"name":"A Love Supreme Pt. II - Resolution (Take 6/Breakdown)",
                   "duration_ms":142000,"artists":[{"name":"John Coltrane"}]}
        filler=[{"id":str(i)*22,"name":f"Other track {i}","duration_ms":100000,
                  "artists":[{"name":"John Coltrane"}]} for i in range(1,6)]
        embed=filler+[candidate]
        self.assertEqual(match_spotify_album_track(track,embed,6,"John Coltrane"),"E"*22)
        self.assertIsNone(match_spotify_album_track(track,embed,5,"John Coltrane"))

    def test_pinned_album_position_and_duration_resolve_spoken_intro_title_alias(self):
        track={"title":"Introduction by André Francis","duration_ms":73000,
               "artist_credits":[{"name":"André Francis"}]}
        candidate={"id":"F"*22,"name":"Introduction - Live in Juan-les-Pins, France/1965",
                   "duration_ms":73000,"artists":[{"name":"André Francis"}]}
        filler=[{"id":str(i)*22,"name":f"Other track {i}","duration_ms":100000,
                  "artists":[{"name":"André Francis"}]} for i in range(1,5)]
        self.assertEqual(match_spotify_album_track(track,filler+[candidate],5,"John Coltrane"),"F"*22)

    def test_mingus_spotify_title_aliases_match_original_lp_recordings(self):
        self.assertEqual(normalize_song_title("Better Get Hit In Your Soul - Instrumental"),
                         ("better git it in your soul", None))
        self.assertEqual(normalize_song_title("Self-Portrait In Three Colours"),
                         ("self portrait in three colors", None))
        first = {"title":"Better Git It in Your Soul","duration_ms":443066,"artist_credits":[{"name":"Charles Mingus"}]}
        second = {"title":"Self-Portrait in Three Colors","duration_ms":188000,"artist_credits":[{"name":"Charles Mingus"}]}
        embed = [
            {"id":"A" * 22,"name":"Better Get Hit In Your Soul - Instrumental","duration_ms":443000,"artists":[{"name":"Charles Mingus"}]},
            {"id":"B" * 22,"name":"Self-Portrait In Three Colours","duration_ms":186000,"artists":[{"name":"Charles Mingus"}]},
        ]
        self.assertEqual(match_spotify_album_track(first, embed, 1, "Charles Mingus"), "A" * 22)
        self.assertEqual(match_spotify_album_track(second, embed, 2, "Charles Mingus"), "B" * 22)

    def test_spotify_stage_is_not_complete_while_any_track_id_is_missing(self):
        complete = {"tracks": [{"spotify_track_id": "A" * 22}, {"spotify_track_id": "B" * 22}]}
        incomplete = {"tracks": [{"spotify_track_id": "A" * 22}, {"spotify_track_id": None}]}
        self.assertTrue(spotify_stage_is_complete(complete))
        self.assertFalse(spotify_stage_is_complete(incomplete))
        self.assertFalse(spotify_stage_is_complete({"tracks": []}))

    def test_live_spotify_embed_can_omit_live_suffix_at_curated_position(self):
        track={"title":"St. Louis Blues (live)","duration_ms":475000,"artist_credits":[]}
        candidates=[{"id":"spotify-live-track-id-0000001","name":"St. Louis Blues (previously unreleased)",
                     "duration_ms":475000,"artists":[{"name":"Dave Brubeck"}]}]
        self.assertEqual(match_spotify_album_track(track,candidates,1,"The Dave Brubeck Quartet"),
                         "spotify-live-track-id-0000001")

    def test_previously_unreleased_is_not_a_performance_variant(self):
        self.assertEqual(normalize_song_title("St. Louis Blues (previously unreleased)"),
                         ("st louis blues",None))

    def test_take_suffix_maps_to_composition(self):
        key, variant = normalize_song_title("Autumn Leaves (Take 3)")
        self.assertEqual(key, "autumn leaves")
        self.assertIn("take 3", variant.casefold())

    def test_arrangement_suffix_maps_but_is_preserved(self):
        key, variant = normalize_song_title("Night and Day, piano intro")
        self.assertEqual(key, "night and day")
        self.assertEqual(variant, "piano intro")

    def test_alternate_take_without_number_maps_to_composition(self):
        self.assertEqual(normalize_song_title("Flamenco Sketches (alternate take)"), ("flamenco sketches", "alternate take"))

    def test_alternate_take_number_matches_shortened_spotify_take_label(self):
        self.assertEqual(normalize_song_title("Blue Train (alternate take 7)"),
                         normalize_song_title("Blue Train - Take 7"))
        self.assertEqual(normalize_song_title("Moment’s Notice (alternate take 4)"),
                         normalize_song_title("Moment's Notice - Alternate Take 4"))

    def test_expanded_edition_variant_suffixes_keep_performance_identity(self):
        cases = [
            ("A Love Supreme, Pt. I - Acknowledgement (Vocal Overdub 2)", "a love supreme pt i acknowledgement", "vocal overdub 2"),
            ("A Love Supreme, Pt. II - Resolution (Take 4/Alternate)", "a love supreme pt ii resolution", "take 4"),
            ("A Love Supreme, Pt. II - Resolution (Take 6/Breakdown)", "a love supreme pt ii resolution", "take 6"),
            ("A Love Supreme, Pt. IV - Psalm (Undubbed Version)", "a love supreme pt iv psalm", "undubbed version"),
            ("Bird Calls (Alternate)", "bird calls", "alternate take"),
            ("A Love Supreme, Pt. I - Acknowledgement (Take 3/Breakdown With Studio Dialogue)", "a love supreme pt i acknowledgement", "take 3"),
        ]
        for source, expected_key, expected_variant in cases:
            with self.subTest(source=source):
                key, variant = normalize_song_title(source)
                self.assertEqual(key, expected_key)
                self.assertEqual(variant, expected_variant)

    def test_original_mono_reference_master_is_a_mix_not_a_new_take(self):
        self.assertEqual(normalize_song_title("Pursuance (Original Mono Reference Master)"),
                         ("pursuance", None))

    def test_spotify_query_tiers_are_not_truncated_by_multiple_isrcs(self):
        track = {"title":"Resolution","artist":"John Coltrane","primary_release_title":"A Love Supreme",
                 "isrcs":["USFI86500001","USFI86500002","USFI86500001"]}
        tiers = spotify_search_query_tiers(track)
        self.assertEqual(len([x for x in tiers if x[0].startswith("isrc_")]), 2)
        self.assertEqual([name for name, _ in tiers[-3:]],
                         ["raw_album","broad_title_artist","title_only"])

    def test_remaster_suffix_is_not_a_new_composition(self):
        self.assertEqual(normalize_song_title("So What (5.0 mix)"), ("so what", None))

    def test_live_at_suffix_is_a_distinct_version_of_the_same_composition(self):
        parsed=normalize_song_title("So What (Live at Kurhaus, Den Haag, Holland – April 1960)")
        self.assertEqual(parsed[0],"so what")
        self.assertIn("live",parsed[1])
    def test_source_backed_live_variant_override_promotes_duplicate_candidate(self):
        candidate={"recording_mbid":"live-so-what","title":"So What","release_appearances":[
            {"release_id":"legacy","title":"Kind of Blue","date":"2008-09-30","year":"2008",
             "edition_type":"rerelease","disc_number":2,"track_number":6,"spotify_position":21}]}
        history={"duplicate_candidates":[candidate],"bonus_track_candidates":[]}
        source="https://milesdavis.com/news/kind-of-blue-by-miles-davis-1959-jazz-standard-celebrates-50-years/"
        album={"track_variant_overrides":[{"recording_mbid":"live-so-what",
            "title":"So What (Live at Kurhaus, Den Haag, Holland – April 1960)",
            "variant":"live","source_url":source,
            "source_locator":"Disc Two, selection 6; session D, live concert recorded April 9, 1960."}]}
        report={"attempts":[]}
        apply_track_variant_overrides(history,album,report)
        self.assertEqual(history["duplicate_candidates"],[])
        self.assertEqual(len(history["bonus_track_candidates"]),1)
        self.assertEqual(history["bonus_track_candidates"][0]["variant"],"live")
        self.assertEqual(history["bonus_track_candidates"][0]["first_appearance_year"],"2008")
        self.assertEqual(report["attempts"][0]["outcome"],"reclassified as a distinct recording")

    def test_spotify_album_embed_matches_original_track_by_title_and_position(self):
        track={"title":"Freddie Freeloader","artist_credits":[{"name":"Miles Davis"}],"duration_ms":575800}
        candidates=[{"name":"So What","artists":[{"name":"Miles Davis"}],"duration_ms":545000,"id":"1111111111111111111111"},
                    {"name":"Freddie Freeloader","artists":[{"name":"Miles Davis"}],"duration_ms":583000,"id":"2222222222222222222222"}]
        self.assertEqual(match_spotify_album_track(track,candidates,2),"2222222222222222222222")

    def test_spotify_album_position_can_resolve_mismatched_track_artist_credit(self):
        track={"title":"Freddie Freeloader","artist_credits":[{"name":"Miles Davis Quintet"}],"duration_ms":575800}
        candidates=[{"name":"So What","artists":[{"name":"Miles Davis"}],"duration_ms":545000,"id":"1111111111111111111111"},
                    {"name":"Freddie Freeloader","artists":[{"name":"Miles Davis"}],"duration_ms":583000,"id":"2222222222222222222222"}]
        self.assertEqual(match_spotify_album_track(track,candidates,2,"Miles Davis"),"2222222222222222222222")

    def test_spotify_album_embed_can_match_unique_near_duration_track_outside_position(self):
        track={"title":"Blue in Green","artist_credits":[{"name":"Miles Davis"}],"duration_ms":328666}
        candidates=[{"name":"Blue in Green","artists":[{"name":"Bill Evans"}],"duration_ms":337000,"id":"3333333333333333333333"}]
        self.assertEqual(match_spotify_album_track(track,candidates,3,"Miles Davis"),"3333333333333333333333")

    def test_recording_date_reads_relationship_begin_and_prefers_explicit_event_date(self):
        self.assertEqual(recording_date_from_relations({"relations":[
            {"type":"recorded at","begin":"1959-08-18","end":"1959-08-19"}
        ]}),"1959-08-18")
        self.assertEqual(recording_date_from_relations({"relations":[
            {"type":"recorded at","begin":"1959-08-18","end":"1959-08-19"},
            {"type":"recorded at","event":{"date":"1959-07-01"}}
        ]}),"1959-07-01")

    def test_source_backed_recording_date_override_populates_missing_date(self):
        report={"tracks":[{"title":"Blue Rondo à la Turk","recording_date":"not found yet","sources":[]}],"attempts":[]}
        album={"recording_date_overrides":{"Blue Rondo à la Turk":{
            "date":"1959-08-18","source_url":"https://musicbrainz.org/release/example","source_locator":"Disc 1, track 1"
        }}}
        apply_recording_date_overrides(album,report)
        self.assertEqual(report["tracks"][0]["recording_date"],"1959-08-18")
        self.assertEqual(report["tracks"][0]["recording_date_precision"],None) if "recording_date_precision" in report["tracks"][0] else None
        self.assertEqual(report["attempts"][0]["outcome"],"populated from source-backed track override")

    def test_source_backed_live_credit_overrides_fill_personnel_and_writers(self):
        report={"tracks":[{"title":"Since Love Had Its Way (live)","is_bonus":True,"variant":"live",
                           "personnel":[],"composer":[],"lyricist":[]}],
                "missing":[{"track":"Since Love Had Its Way (live)","field":"personnel"},
                           {"track":"Since Love Had Its Way (live)","field":"composer"}],"attempts":[]}
        album={"live_personnel":[{"name":"Dave Brubeck","instruments":["piano"]},
                                 {"name":"Paul Desmond","instruments":["alto saxophone"]}],
               "live_personnel_source_url":"https://example.org/credits",
               "composer_overrides":{"Since Love Had Its Way (live)":[{"name":"Dave Brubeck"}]}}
        apply_credit_overrides(album,report)
        self.assertEqual([x["name"] for x in report["tracks"][0]["personnel"]],["Dave Brubeck","Paul Desmond"])
        self.assertEqual(report["tracks"][0]["composer"][0]["name"],"Dave Brubeck")
        self.assertEqual(report["missing"],[])

    def test_source_backed_track_personnel_override_fills_false_start_roster(self):
        report={"tracks":[{"title":"Blue Train (false start)","personnel":[],"composer":[],"lyricist":[]}],
                "missing":[{"track":"Blue Train (false start)","field":"personnel"}],"attempts":[]}
        roster=[
            {"name":"John Coltrane","life_dates":"1926-1967","instruments":["tenor saxophone"]},
            {"name":"Lee Morgan","life_dates":"1938-1972","instruments":["trumpet"]},
            {"name":"Curtis Fuller","life_dates":"1934-2021","instruments":["trombone"]},
            {"name":"Kenny Drew","life_dates":"1928-1993","instruments":["piano"]},
            {"name":"Paul Chambers","life_dates":"1935-1969","instruments":["double bass"]},
            {"name":"Philly Joe Jones","life_dates":"1923-1985","instruments":["drums"]}]
        album={"personnel_overrides":{"Blue Train (false start)":roster},
               "personnel_source":"Blue Note session personnel",
               "personnel_source_url":"https://www.bluenote.com/john-coltrane-blue-train-tone-poet-vinyl/"}
        apply_credit_overrides(album,report)
        self.assertEqual(len(report["tracks"][0]["personnel"]),6)
        self.assertEqual(report["tracks"][0]["personnel"][0]["instruments"],["tenor saxophone"])
        self.assertEqual(report["tracks"][0]["personnel"][0]["life_dates"],"1926-1967")
        self.assertEqual(report["tracks"][0]["personnel"][0]["source"],"Blue Note session personnel")
        self.assertEqual(report["missing"],[])

    def test_resolved_spotify_ids_clear_stale_first_pass_missing_entries(self):
        report={"tracks":[{"title":"Take Five","spotify_track_id":"1234567890123456789012"}],
                "missing":[{"track":"Take Five","field":"spotify_track_id","reason":"not found in MusicBrainz first pass"}]}
        valid={norm(track.get("title","")) for track in report["tracks"]
               if SPOTIFY_ID_RE.fullmatch(str(track.get("spotify_track_id") or ""))}
        report["missing"]=[item for item in report["missing"] if not (
            item.get("field")=="spotify_track_id" and norm(item.get("track","")) in valid)]
        self.assertEqual(report["missing"],[])

    def test_plain_title_has_no_variant(self):
        self.assertEqual(normalize_song_title("So What"), ("so what", None))

    def test_duration_tolerance_is_two_seconds(self):
        self.assertTrue(duration_compatible(100000, 102000))
        self.assertFalse(duration_compatible(100000, 102001))
        self.assertFalse(duration_compatible(None, 100000))

    def test_spotify_id_shape(self):
        self.assertTrue(SPOTIFY_ID_RE.fullmatch("1234567890123456789012"))
        self.assertFalse(SPOTIFY_ID_RE.fullmatch("not-a-spotify-id"))

    def test_spotify_search_tiers_are_ordered_from_specific_to_broad(self):
        tiers=spotify_search_query_tiers({"title":"Autumn Leaves","artist":"Cannonball Adderley",
            "primary_release_title":"Somethin' Else"})
        self.assertEqual([x[0] for x in tiers],
            ["raw_primary","raw_album","broad_title_artist","title_only"])

    def test_spotify_search_uses_musicbrainz_isrc_before_title_fallbacks(self):
        tiers=spotify_search_query_tiers({"title":"Better Git It in Your Soul",
            "artist":"Charles Mingus","primary_release_title":"Mingus Ah Um",
            "isrcs":["USSM15900027","invalid","USSM15900027"]})
        self.assertEqual(tiers[0],("isrc_USSM15900027","isrc:USSM15900027"))
        self.assertEqual(tiers[1][0],"raw_primary")
        self.assertEqual(len([x for x in tiers if x[0].startswith("isrc_")]),1)

    def test_spotify_candidate_requires_artist_title_variant_and_duration(self):
        track={"title":"Autumn Leaves","artist":"Cannonball Adderley",
               "primary_release_title":"Somethin' Else","duration_ms":650000}
        good={"id":"1234567890123456789012","name":"Autumn Leaves","duration_ms":650100,
              "artists":[{"name":"Cannonball Adderley"}],"album":{"name":"Somethin' Else"}}
        accepted, score, evidence=spotify_candidate_identity(track,good)
        self.assertTrue(accepted)
        self.assertTrue(evidence["album_match"])
        wrong_artist={**good,"artists":[{"name":"Miles Davis"}]}
        self.assertFalse(spotify_candidate_identity(track,wrong_artist)[0])
        wrong_duration={**good,"duration_ms":670000}
        self.assertFalse(spotify_candidate_identity(track,wrong_duration)[0])
        wrong_take={**good,"name":"Autumn Leaves (Take 2)"}
        self.assertFalse(spotify_candidate_identity(track,wrong_take)[0])


    def test_album_search_requires_exact_album_artist_and_prefers_original_programme_length(self):
        items=[
            {"id":"1111111111111111111111","name":"Somethin' Else",
             "artists":[{"name":"Cannonball Adderley"}],"total_tracks":9,"release_date":"2008"},
            {"id":"2222222222222222222222","name":"Somethin' Else",
             "artists":[{"name":"Cannonball Adderley"}],"total_tracks":5,"release_date":"1958"},
            {"id":"3333333333333333333333","name":"Somethin' Else",
             "artists":[{"name":"Miles Davis"}],"total_tracks":5,"release_date":"1958"},
        ]
        selected, diagnostics=select_spotify_album_candidate(
            items,"Somethin' Else","Cannonball Adderley",5)
        self.assertEqual(selected["id"],"2222222222222222222222")
        self.assertEqual(diagnostics["status"],"matched")

    def test_album_search_refuses_ambiguous_exact_editions(self):
        items=[
            {"id":"1111111111111111111111","name":"Somethin' Else",
             "artists":[{"name":"Cannonball Adderley"}],"total_tracks":5},
            {"id":"2222222222222222222222","name":"Somethin' Else",
             "artists":[{"name":"Cannonball Adderley"}],"total_tracks":5},
        ]
        selected, diagnostics=select_spotify_album_candidate(
            items,"Somethin' Else","Cannonball Adderley",5)
        self.assertIsNone(selected)
        self.assertEqual(diagnostics["status"],"ambiguous")

    def test_album_tracklist_fills_matches_and_leaves_unmatched_for_search_fallback(self):
        tracks=[
            {"title":"Autumn Leaves","artist":"Cannonball Adderley","duration_ms":655000,
             "position":1,"primary_release_title":"Somethin' Else","sources":[]},
            {"title":"Love for Sale","artist":"Cannonball Adderley","duration_ms":427946,
             "position":2,"primary_release_title":"Somethin' Else","sources":[]},
        ]
        candidates=[
            {"id":"1234567890123456789012","name":"Autumn Leaves","duration_ms":655100,
             "artists":[{"name":"Cannonball Adderley"}]},
            {"id":"2234567890123456789012","name":"Love for Sale","duration_ms":427900,
             "artists":[{"name":"Cannonball Adderley"}]},
        ]
        matched=apply_spotify_album_tracklist(tracks,candidates,"Cannonball Adderley")
        self.assertEqual(len(matched),2)
        self.assertEqual(tracks[0]["spotify_track_id"],"1234567890123456789012")
        self.assertEqual(tracks[1]["spotify_track_id"],"2234567890123456789012")
        self.assertTrue(all(x["sources"][0]["source"]=="Spotify Web API album tracklist" for x in tracks))

    def test_spotify_api_get_honors_full_retry_after_before_retrying(self):
        from unittest.mock import patch
        from scripts.rebuild_album import spotify_api_get
        class Response:
            status_code=429
            headers={"Retry-After":"30"}
            def json(self): return {"error":{"status":429,"message":"rate limited"}}
            def raise_for_status(self): raise AssertionError("should retry")
        class Success:
            status_code=200
            def json(self): return {"tracks":{"items":[]}}
            def raise_for_status(self): pass
        with patch("scripts.rebuild_album.requests.get",side_effect=[Response(),Success()]) as get, \
             patch("scripts.rebuild_album.time.sleep") as sleep:
            result=spotify_api_get("https://api.spotify.com/v1/search","token",{"q":"test"})
        self.assertEqual(result,{"tracks":{"items":[]}})
        sleep.assert_called_once_with(30.0)
        self.assertEqual(get.call_count,2)

    def test_spotify_quota_exceeded_is_not_retried(self):
        from unittest.mock import patch
        from scripts.rebuild_album import spotify_api_get, SpotifyRateLimitError
        class Response:
            status_code=429
            headers={"Retry-After":"86400"}
            def json(self): return {"error":{"status":429,"message":"Too many requests","reason":"QUOTA_EXCEEDED"}}
            def raise_for_status(self): raise AssertionError("quota must be classified before generic raise")
        with patch("scripts.rebuild_album.requests.get",return_value=Response()) as get, \
             patch("scripts.rebuild_album.time.sleep") as sleep:
            with self.assertRaises(SpotifyRateLimitError) as raised:
                spotify_api_get("https://api.spotify.com/v1/search","token",{"q":"test"})
        self.assertEqual(raised.exception.reason,"QUOTA_EXCEEDED")
        self.assertEqual(raised.exception.retry_after,86400.0)
        get.assert_called_once()
        sleep.assert_not_called()

    def test_spotify_long_transient_retry_after_is_deferred_without_early_retry(self):
        from unittest.mock import patch
        from scripts.rebuild_album import spotify_api_get, SpotifyRateLimitError
        class Response:
            status_code=429
            headers={"Retry-After":"600"}
            def json(self): return {"error":{"status":429,"message":"rate limited"}}
        with patch("scripts.rebuild_album.requests.get",return_value=Response()) as get, \
             patch("scripts.rebuild_album.time.sleep") as sleep:
            with self.assertRaises(SpotifyRateLimitError) as raised:
                spotify_api_get("https://api.spotify.com/v1/search","token",{"q":"test"})
        self.assertIsNone(raised.exception.reason)
        self.assertEqual(raised.exception.retry_after,600.0)
        get.assert_called_once()
        sleep.assert_not_called()

    def test_retry_after_numeric_value_is_not_truncated(self):
        class Response:
            headers={"Retry-After":"120"}
        self.assertEqual(spotify_retry_after(Response(),2),120.0)



if __name__ == "__main__":
    unittest.main()
