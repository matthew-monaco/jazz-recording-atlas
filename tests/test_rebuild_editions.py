import unittest
from scripts.rebuild_editions import discover_release_history

def artist_credit(name):
    return [{"name":name,"artist":{"name":name}}]

def track(rid,title,position):
    return {"recording":{"id":rid,"title":title,"artist-credit":artist_credit("Miles Davis")},"position":str(position)}

class FakeMusicBrainz:
    def get(self,path,params):
        return {"release-count":3,"releases":[
            {"id":"original","title":"Kind of Blue","date":"1959-08-17","artist-credit":artist_credit("Miles Davis"),
             "media":[{"tracks":[track("so-what","So What",1),track("blue-green","Blue in Green",2)]}]},
            {"id":"rerelease","title":"Kind of Blue Legacy Edition","date":"1997-01-01","artist-credit":artist_credit("Miles Davis"),
             "media":[{"tracks":[track("so-what","So What",1),track("blue-green","Blue in Green",2),
                 track("alt-take","Flamenco Sketches (alternate take)",3)]}]},
            {"id":"later","title":"Kind of Blue Remaster","date":"2008-01-01","artist-credit":artist_credit("Miles Davis"),
             "media":[{"tracks":[track("so-what","So What",1),track("blue-green","Blue in Green",2),
                 track("alt-take","Flamenco Sketches (alternate take)",3)]}]}
        ]}

class EditionHistoryTests(unittest.TestCase):
    def test_later_appearance_and_bonus_track_are_distinguished(self):
        originals=[{"recording_mbid":"so-what","title":"So What"},{"recording_mbid":"blue-green","title":"Blue in Green"}]
        result=discover_release_history(FakeMusicBrainz(),"group","original",originals,"1959-08-17","Kind of Blue","Miles Davis",["rerelease","later"])
        self.assertEqual(len(result["appearances"]["so-what"]),2)
        self.assertEqual(len(result["bonus_track_candidates"]),1)
        bonus=result["bonus_track_candidates"][0]
        self.assertEqual(bonus["recording_mbid"],"alt-take")
        self.assertEqual(bonus["first_appearance_year"],"1997")
        self.assertEqual(len(bonus["release_appearances"]),2)

if __name__=="__main__": unittest.main()
