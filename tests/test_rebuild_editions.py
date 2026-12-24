import unittest
from scripts.rebuild_editions import discover_release_history, title_parts

def artist_credit(name):
    return [{"name":name,"artist":{"name":name}}]

def track(rid,title,position,live=False):
    recording={"id":rid,"title":title,"artist-credit":artist_credit("Miles Davis")}
    if live: recording["relations"]=[{"type":"live recording of"}]
    return {"recording":recording,"position":str(position)}

class FakeMusicBrainz:
    def get(self,path,params):
        return {"release-count":3,"releases":[
            {"id":"original","title":"Kind of Blue","date":"1959-08-17","artist-credit":artist_credit("Miles Davis"),
             "media":[{"tracks":[track("so-what","So What",1),track("blue-green","Blue in Green",2)]}]},
            {"id":"rerelease","title":"Kind of Blue Legacy Edition","date":"1997-01-01","artist-credit":artist_credit("Miles Davis"),
             "media":[{"tracks":[track("so-what","So What",1),track("blue-green","Blue in Green",2),
                 track("alt-take","Flamenco Sketches (alternate take)",3),track("live-so-what","So What",4,live=True)]}]},
            {"id":"later","title":"Kind of Blue Remaster","date":"2008-01-01","artist-credit":artist_credit("Miles Davis"),
             "media":[{"tracks":[track("so-what","So What",1),track("blue-green","Blue in Green",2),
                 track("alt-take","Flamenco Sketches (alternate take)",3)]}]}
        ]}

class EditionHistoryTests(unittest.TestCase):
    def test_later_appearance_and_bonus_track_are_distinguished(self):
        originals=[{"recording_mbid":"so-what","title":"So What"},{"recording_mbid":"blue-green","title":"Blue in Green"}]
        result=discover_release_history(FakeMusicBrainz(),"group","original",originals,"1959-08-17","Kind of Blue","Miles Davis",["rerelease","later"])
        self.assertEqual(len(result["appearances"]["so-what"]),2)
        self.assertEqual(len(result["bonus_track_candidates"]),2)
        bonus=next(x for x in result["bonus_track_candidates"] if x["recording_mbid"]=="alt-take")
        live=next(x for x in result["bonus_track_candidates"] if x["recording_mbid"]=="live-so-what")
        self.assertEqual(bonus["first_appearance_year"],"1997")
        self.assertEqual(len(bonus["release_appearances"]),2)
        self.assertEqual(live["variant"],"live")

    def test_unreviewed_expanded_edition_does_not_add_bonus_tracks(self):
        titles=["So What","Freddie Freeloader","Blue in Green","All Blues","Flamenco Sketches"]
        originals=[{"recording_mbid":f"original-{i}","title":title} for i,title in enumerate(titles)]
        rows=[track(f"original-{i}",title,i+1) for i,title in enumerate(titles)]
        rows += [track("take-2","Flamenco Sketches (alternate take)",6),track("new-song","Song Not On Original LP",7)]
        class ExpandedOnly:
            def get(self,path,params):
                return {"release-count":1,"releases":[
                    {"id":"expanded","title":"Kind of Blue Legacy Edition","date":"1997-01-01",
                     "artist-credit":artist_credit("Miles Davis"),"media":[{"tracks":rows}]}]}
        result=discover_release_history(ExpandedOnly(),"group","original",originals,"1959-08-17","Kind of Blue","Miles Davis")
        self.assertEqual(result["qualifying_release_count"],1)
        self.assertEqual(result["bonus_track_candidates"],[])

    def test_curated_edition_is_fetched_when_missing_from_release_group_browse(self):
        titles=["So What","Freddie Freeloader","Blue in Green","All Blues","Flamenco Sketches"]
        originals=[{"recording_mbid":f"original-{i}","title":title} for i,title in enumerate(titles)]
        original_release={"id":"original","title":"Kind of Blue","date":"1959-08-17",
            "artist-credit":artist_credit("Miles Davis"),
            "media":[{"tracks":[track(f"original-{i}",title,i+1) for i,title in enumerate(titles)]}]}
        expanded_rows=[track(f"original-{i}",title,i+1) for i,title in enumerate(titles)]
        expanded_rows += [track(f"bonus-{i}",title,6+i) for i,title in enumerate(
            ["On Green Dolphin Street","Fran-Dance","Stella by Starlight","Love for Sale",
             "Fran-Dance (alternate take)","Flamenco Sketches (alternate take)"])]
        class CuratedReleaseOnly:
            def get(self,path,params):
                return {"release-count":1,"releases":[original_release]}
            def release(self,release_id):
                return {"id":release_id,"title":"Kind of Blue Legacy Edition","date":"2009-01-01",
                    "artist-credit":artist_credit("Miles Davis"),"media":[{"tracks":expanded_rows}]}
        result=discover_release_history(CuratedReleaseOnly(),"group","original",originals,
            "1959-08-17","Kind of Blue","Miles Davis",["legacy-not-in-browse"])
        self.assertEqual(result["qualifying_release_count"],1)
        self.assertEqual({x["title"] for x in result["bonus_track_candidates"]},
            {"On Green Dolphin Street","Fran-Dance","Stella by Starlight","Love for Sale",
             "Fran-Dance (alternate take)","Flamenco Sketches (alternate take)"})
        self.assertEqual(result["curated_release_fetch_failures"],[])

    def test_curated_bonus_track_with_member_artist_credit_is_kept(self):
        originals=[{"recording_mbid":"one","title":"Blue Rondo à la Turk"}]
        rows=[track("one","Blue Rondo à la Turk",1)]
        bonus=track("live-bonus","St. Louis Blues (live)",2,live=True)
        bonus["recording"]["artist-credit"]=artist_credit("Dave Brubeck")
        rows.append(bonus)
        class BrubeckMemberCredit:
            def get(self,path,params):
                return {"release-count":1,"releases":[
                    {"id":"original","title":"Time Out","date":"1959","artist-credit":artist_credit("The Dave Brubeck Quartet"),
                     "media":[{"tracks":[rows[0]]}]},
                    {"id":"legacy","title":"Time Out Legacy Edition","date":"2009-05-21",
                     "artist-credit":artist_credit("The Dave Brubeck Quartet"),"media":[{"tracks":rows}]}]}
        result=discover_release_history(BrubeckMemberCredit(),"group","original",originals,
            "1959","Time Out","The Dave Brubeck Quartet",["legacy"])
        self.assertEqual([x["recording_mbid"] for x in result["bonus_track_candidates"]],["live-bonus"])

    def test_mix_of_an_alternate_take_attaches_to_the_take_not_the_original(self):
        titles=["So What","Freddie Freeloader","Blue in Green","All Blues","Flamenco Sketches"]
        originals=[{"recording_mbid":f"original-{i}","title":title} for i,title in enumerate(titles)]
        base=[track(f"original-{i}",title,i+1) for i,title in enumerate(titles)]
        class MixEditions:
            def get(self,path,params):
                return {"release-count":2,"releases":[
                    {"id":"take","title":"Kind of Blue Legacy Edition","date":"1997-01-01",
                     "artist-credit":artist_credit("Miles Davis"),
                     "media":[{"tracks":base+[track("alt-take","Flamenco Sketches (alternate take)",6)]}]},
                    {"id":"mix","title":"Kind of Blue 5.0 Mix","date":"2001-08-14",
                     "artist-credit":artist_credit("Miles Davis"),
                     "media":[{"tracks":base+[track("alt-mix","Flamenco Sketches (alternate take, 5.0 mix)",6)]}]}
                ]}
        result=discover_release_history(MixEditions(),"group","original",originals,
            "1959-08-17","Kind of Blue","Miles Davis",["take","mix"])
        self.assertEqual(title_parts("Flamenco Sketches (alternate take, 5.0 mix)"),
                         ("flamenco sketches","alternate take"))
        self.assertEqual(len(result["bonus_track_candidates"]),1)
        self.assertEqual(result["bonus_track_candidates"][0]["recording_mbid"],"alt-take")
        self.assertEqual(len(result["bonus_track_candidates"][0]["release_appearances"]),2)
        self.assertEqual(result["duplicate_candidates"],[])

    def test_earlier_independent_album_appearance_still_belongs_in_later_expanded_tracklist(self):
        titles=["So What","Freddie Freeloader","Blue in Green","All Blues","Flamenco Sketches"]
        originals=[{"recording_mbid":f"original-{i}","title":title} for i,title in enumerate(titles)]
        rows=[track(f"original-{i}",title,i+1) for i,title in enumerate(titles)]
        rows += [track("stella","Stella by Starlight",6),track("alt-take","Flamenco Sketches (alternate take)",7)]
        class CrossCatalogue:
            def get(self,path,params):
                if path=="/release":
                    return {"release-count":1,"releases":[
                        {"id":"expanded","title":"Kind of Blue 50th Anniversary Edition","date":"2008-01-01",
                         "artist-credit":artist_credit("Miles Davis"),"media":[{"tracks":rows}]}]}
                raise AssertionError(path)
        result=discover_release_history(CrossCatalogue(),"kind-of-blue-group","original",originals,
            "1959-08-17","Kind of Blue","Miles Davis",["expanded"])
        self.assertEqual({x["recording_mbid"] for x in result["bonus_track_candidates"]},{"stella","alt-take"})
        self.assertEqual(result["excluded_candidates"],[])

    def test_companion_disc_only_adds_target_album_alternate_takes(self):
        originals=[{"recording_mbid":"one","title":"Blue Rondo à la Turk"},
                   {"recording_mbid":"two","title":"Strange Meadow Lark"}]
        target_rows=[track("one","Blue Rondo à la Turk",1),track("two","Strange Meadow Lark",2),
                     track("bonus-song","New Song",3)]
        companion_rows=[track("alt-one","Blue Rondo à la Turk (alternate)",1),
                        track("companion-song","Companion Album Song",2)]
        class AnniversaryBox:
            def get(self,path,params):
                return {"release-count":1,"releases":[
                    {"id":"original","title":"Time Out","date":"1959-12","artist-credit":artist_credit("The Dave Brubeck Quartet"),
                     "media":[{"title":"Time Out","tracks":target_rows}]},
                    {"id":"box","title":"Time Out 50th Anniversary Edition","date":"2009-01-01",
                     "artist-credit":artist_credit("The Dave Brubeck Quartet"),
                     "media":[{"title":"Time Out","tracks":target_rows},
                              {"title":"Dave Brubeck's Greatest Hits","tracks":companion_rows}]}]}
        result=discover_release_history(AnniversaryBox(),"group","original",originals,
            "1959-12","Time Out","The Dave Brubeck Quartet",["box"])
        self.assertEqual({x["recording_mbid"] for x in result["bonus_track_candidates"]},
                         {"bonus-song","alt-one"})
        self.assertNotIn("companion-song",{x["recording_mbid"] for x in result["bonus_track_candidates"]})

    def test_original_mono_reference_master_maps_to_original_recording(self):
        originals=[{"recording_mbid":"one","title":"Pursuance"}]
        class MonoMaster:
            def get(self,path,params):
                return {"release-count":1,"releases":[
                    {"id":"original","title":"A Love Supreme","date":"1965-01","artist-credit":artist_credit("John Coltrane"),
                     "media":[{"tracks":[track("one","Pursuance",1)]}]},
                    {"id":"expanded","title":"A Love Supreme: The Complete Masters","date":"2015-11-20",
                     "artist-credit":artist_credit("John Coltrane"),
                     "media":[{"tracks":[track("one","Pursuance",1),
                                         track("mono","Pursuance (Original Mono Reference Master)",2)]}]}]}
        result=discover_release_history(MonoMaster(),"group","original",originals,
            "1965-01","A Love Supreme","John Coltrane",["expanded"])
        self.assertIn("one",result["appearances"])
        self.assertEqual(result["bonus_track_candidates"],[])
        self.assertEqual(result["duplicate_candidates"],[])

    def test_alternate_mix_is_an_appearance_not_a_bonus_recording(self):
        titles=["So What","Freddie Freeloader","Blue in Green","All Blues","Flamenco Sketches"]
        originals=[{"recording_mbid":f"original-{i}","title":title} for i,title in enumerate(titles)]
        rows=[track(f"original-{i}",title,i+1) for i,title in enumerate(titles)]
        rows[0]=track("stereo-mix","So What (stereo mix)",1)
        class MixEdition:
            def get(self,path,params):
                return {"release-count":1,"releases":[
                    {"id":"mix","title":"Kind of Blue Stereo Mix","date":"1997-01-01",
                     "artist-credit":artist_credit("Miles Davis"),"media":[{"tracks":rows}]}]}
        result=discover_release_history(MixEdition(),"group","original",originals,"1959-08-17","Kind of Blue","Miles Davis",["mix"])
        self.assertIn("original-0",result["appearances"])
        self.assertEqual(len(result["bonus_track_candidates"]),0)
        self.assertEqual(len(result["duplicate_candidates"]),0)

if __name__=="__main__": unittest.main()
