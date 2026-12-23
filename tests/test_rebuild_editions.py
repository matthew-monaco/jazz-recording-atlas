import unittest
from scripts.rebuild_editions import discover_release_history

class FakeMusicBrainz:
    def get(self,path,params):
        return {"release-count":3,"releases":[
            {"id":"original","title":"Original","date":"1959-08-17","media":[{"tracks":[
                {"recording":{"id":"so-what","title":"So What"}},{"recording":{"id":"blue-green","title":"Blue in Green"}}]}]},
            {"id":"rerelease","title":"Kind of Blue Legacy Edition","date":"1997-01-01","media":[{"tracks":[
                {"recording":{"id":"so-what","title":"So What"}},{"recording":{"id":"blue-green","title":"Blue in Green"}},
                {"recording":{"id":"alt-take","title":"Flamenco Sketches (alternate take)"}}]}]},
            {"id":"later","title":"Kind of Blue Remaster","date":"2008-01-01","media":[{"tracks":[
                {"recording":{"id":"alt-take","title":"Flamenco Sketches (alternate take)"}}]}]}
        ]}

class EditionHistoryTests(unittest.TestCase):
    def test_later_appearance_and_bonus_track_are_distinguished(self):
        result=discover_release_history(FakeMusicBrainz(),"group","original",{"so-what","blue-green"},"1959-08-17")
        self.assertEqual(len(result["appearances"]["so-what"]),1)
        self.assertEqual(len(result["bonus_track_candidates"]),1)
        bonus=result["bonus_track_candidates"][0]
        self.assertEqual(bonus["recording_mbid"],"alt-take")
        self.assertEqual(bonus["first_appearance_year"],"1997")
        self.assertEqual(len(bonus["release_appearances"]),2)

if __name__=="__main__": unittest.main()
