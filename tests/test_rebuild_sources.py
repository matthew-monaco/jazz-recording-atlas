import unittest
from scripts.rebuild_sources import apply_wikipedia, apply_discogs, apply_official_session_guide
from unittest.mock import patch

class SecondarySourceTests(unittest.TestCase):
    def test_unscoped_album_personnel_is_not_assigned_to_each_track(self):
        track={"title":"Blue in Green","position":3,"personnel":[],"recording_date":None,"sources":[]}
        extract="Personnel\nMiles Davis – trumpet\nJohn Coltrane – tenor saxophone\n\nReception\nSome text."
        apply_wikipedia(track,extract,"https://en.wikipedia.org/wiki/Kind_of_Blue")
        self.assertEqual(track["personnel"],[])
        self.assertEqual(len(track["album_personnel_leads"]),2)

    def test_wikipedia_recording_year_can_be_extracted(self):
        track={"title":"So What","position":1,"personnel":[],"recording_date":None,"sources":[]}
        extract="Kind of Blue\nRecorded March 2, 1959 at Columbia 30th Street Studio.\n"
        apply_wikipedia(track,extract,"https://en.wikipedia.org/wiki/Kind_of_Blue")
        self.assertIsNone(track["recording_date"])
        self.assertEqual(track["album_recording_date_lead"],"March 2, 1959")

    def test_official_session_guide_fills_session_scoped_rosters_and_dates(self):
        html="<div>Disc One – Selections: 1. So What (B) • 2. Freddie Freeloader – Studio Sequence 1 (B) • 3. So What (D, previously released in unauthorized form)</div><p>Key to recordings</p>"
        class Response:
            text=html
            def raise_for_status(self): pass
        tracks=[
            {"title":"So What","composition_key":"so what","variant":None,"personnel":[{"name":"Miles Davis"}],"recording_date":"not found yet","sources":[]},
            {"title":"Freddie Freeloader (studio sequence 1)","composition_key":"freddie freeloader","variant":"studio sequence 1","personnel":[],"recording_date":"not found yet","sources":[]},
            {"title":"So What (Live)","composition_key":"so what","variant":"live","personnel":[],"recording_date":"not found yet","sources":[]},
        ]
        report={"tracks":tracks,"attempts":[]}
        with patch("scripts.rebuild_sources.requests.get",return_value=Response()):
            ok,note=apply_official_session_guide({"official_metadata_url":"https://milesdavis.com/albums/kind-of-blue-legacy-edition/"},report)
        self.assertTrue(ok,note)
        self.assertEqual(tracks[0]["recording_date"],"1959-03-02")
        self.assertEqual(tracks[1]["recording_date"],"1959-03-02")
        self.assertEqual(tracks[1]["personnel"][3]["name"],"Wynton Kelly")
        self.assertEqual(tracks[2]["recording_date"],"1960-04-09")
        self.assertEqual(len(tracks[2]["personnel"]),5)

    def test_discogs_credits_only_use_track_specific_entries(self):
        track={"title":"So What","composition_key":"so what","composer":[],"lyricist":[],"personnel":[],"sources":[]}
        release={"tracklist":[{"type_":"track","title":"So What","position":"1","extraartists":[
            {"name":"Miles Davis","role":"Composed By"},{"name":"Jimmy Cobb","role":"Drums"}]}]}
        apply_discogs(track,release,"https://discogs.com/release/1")
        self.assertEqual(track["composer"][0]["name"],"Miles Davis")
        self.assertEqual(track["personnel"][0]["name"],"Jimmy Cobb")

if __name__=="__main__": unittest.main()
