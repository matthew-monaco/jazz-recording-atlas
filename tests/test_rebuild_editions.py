import unittest
from scripts.rebuild_editions import discover_release_history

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

    def test_expanded_edition_discovered_without_curated_release_ids(self):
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
        self.assertEqual({x["recording_mbid"] for x in result["bonus_track_candidates"]},{"take-2","new-song"})
        take=next(x for x in result["bonus_track_candidates"] if x["recording_mbid"]=="take-2")
        self.assertEqual(take["first_appearance_label"],"from 1997 expanded rerelease")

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
        result=discover_release_history(MixEdition(),"group","original",originals,"1959-08-17","Kind of Blue","Miles Davis")
        self.assertIn("original-0",result["appearances"])
        self.assertEqual(len(result["bonus_track_candidates"]),0)
        self.assertEqual(len(result["duplicate_candidates"]),0)

if __name__=="__main__": unittest.main()
