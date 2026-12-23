import unittest
from scripts.rebuild_sources import apply_wikipedia, apply_discogs, apply_official_session_guide, enrich_missing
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

    def test_wikipedia_personnel_track_numbers_are_applied_per_recording(self):
        extract="""Personnel
John Handy – alto saxophone (1, 6, 7, 9, 10, 11, 12), clarinet (8), tenor saxophone (2)
Booker Ervin – tenor saxophone
Shafi Hadi – tenor saxophone (2, 3, 4, 7, 8, 10), alto saxophone (1, 5, 6, 9, 12)
Willie Dennis – trombone (3, 4, 5, 12)
Jimmy Knepper – trombone (1, 7, 8, 9, 10)
Horace Parlan – piano
Charles Mingus – double bass, piano (10)
Dannie Richmond – drums

Certifications
"""
        first={"title":"Better Git It in Your Soul","position":1,"personnel":[],"recording_date":"not found yet","sources":[]}
        second={"title":"Goodbye Pork Pie Hat","position":2,"personnel":[],"recording_date":"not found yet","sources":[]}
        apply_wikipedia(first,extract,"https://en.wikipedia.org/wiki/Mingus_Ah_Um")
        apply_wikipedia(second,extract,"https://en.wikipedia.org/wiki/Mingus_Ah_Um")
        first_names={p["name"]:p["instruments"] for p in first["personnel"]}
        second_names={p["name"]:p["instruments"] for p in second["personnel"]}
        self.assertIn("John Handy",first_names)
        self.assertEqual(first_names["John Handy"],["alto saxophone"])
        self.assertEqual(second_names["John Handy"],["tenor saxophone"])
        self.assertIn("Booker Ervin",first_names)
        self.assertIn("Booker Ervin",second_names)
        self.assertNotIn("Willie Dennis",first_names)
        third={"title":"Boogie Stop Shuffle","position":3,"personnel":[],"recording_date":"not found yet","sources":[]}
        apply_wikipedia(third,extract,"https://en.wikipedia.org/wiki/Mingus_Ah_Um")
        third_names={p["name"]:p["instruments"] for p in third["personnel"]}
        self.assertIn("Willie Dennis",third_names)

    def test_wikipedia_track_session_note_maps_date_by_track_number(self):
        extract="Tracks 1, 6, 7, 8, 9 and 10 recorded on May 5, 1959; tracks 2, 3, 4, 5, 11 and 12 recorded on May 12, 1959."
        first={"title":"Better Git It in Your Soul","position":1,"personnel":[],"recording_date":"not found yet","sources":[]}
        second={"title":"Goodbye Pork Pie Hat","position":2,"personnel":[],"recording_date":"not found yet","sources":[]}
        apply_wikipedia(first,extract,"https://en.wikipedia.org/wiki/Mingus_Ah_Um")
        apply_wikipedia(second,extract,"https://en.wikipedia.org/wiki/Mingus_Ah_Um")
        self.assertEqual(first["recording_date"],"1959-05-05")
        self.assertEqual(second["recording_date"],"1959-05-12")

    def test_wikipedia_is_checked_even_when_musicbrainz_required_fields_are_complete(self):
        html="""<html><body><h2>Personnel</h2><ul>
        <li>John Handy – alto saxophone (1), tenor saxophone (2)</li>
        <li>Booker Ervin – tenor saxophone</li>
        </ul><h2>Notes</h2><p>Tracks 1 and 2 recorded on May 5, 1959.</p></body></html>"""
        class Response:
            def raise_for_status(self): pass
            def json(self):
                return {"query":{"pages":{"123":{"extract":"Personnel\nJohn Handy – alto saxophone (1), tenor saxophone (2)\nBooker Ervin – tenor saxophone\n\nNotes\nTracks 1 and 2 recorded on May 5, 1959."}}}}
        track={"title":"Better Git It in Your Soul","position":1,"artist":"Charles Mingus",
               "primary_release_title":"Mingus Ah Um","earliest_release_year":"1959",
               "composer":[{"name":"Charles Mingus","life_dates":"1922-1979"}],
               "duration_ms":440000,"personnel":[{"name":"Charles Mingus","instruments":["double bass"]}],
               "recording_date":"not found yet","sources":[]}
        report={"tracks":[track],"missing":[],"attempts":[],"original_track_count":1}
        album={"title":"Mingus Ah Um","artist":"Charles Mingus",
               "wikipedia_url":"https://en.wikipedia.org/wiki/Mingus_Ah_Um","expected_original_tracks":1}
        with patch("scripts.rebuild_sources.requests.get",return_value=Response()):
            enrich_missing(album,report)
        names={p["name"]:p["instruments"] for p in track["personnel"]}
        self.assertEqual(names["John Handy"],["alto saxophone"])
        self.assertIn("Booker Ervin",names)
        self.assertEqual(track["recording_date"],"1959-05-05")
        self.assertEqual(report["album_metadata"]["wikipedia_source_url"],album["wikipedia_url"])

    def test_discogs_credits_only_use_track_specific_entries(self):
        track={"title":"So What","composition_key":"so what","composer":[],"lyricist":[],"personnel":[],"sources":[]}
        release={"tracklist":[{"type_":"track","title":"So What","position":"1","extraartists":[
            {"name":"Miles Davis","role":"Composed By"},{"name":"Jimmy Cobb","role":"Drums"}]}]}
        apply_discogs(track,release,"https://discogs.com/release/1")
        self.assertEqual(track["composer"][0]["name"],"Miles Davis")
        self.assertEqual(track["personnel"][0]["name"],"Jimmy Cobb")

if __name__=="__main__": unittest.main()
